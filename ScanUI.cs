using System;
using System.IO;
using System.Text;
using Windows.Data.Pdf;
using Windows.Media.Ocr;
using Windows.Graphics.Imaging;
using Windows.Globalization;
using Windows.Storage.Streams;

class ScanUI {
    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    static extern IntPtr CreateJobObject(IntPtr attr,IntPtr name);
    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    static extern bool SetInformationJobObject(IntPtr job,int kind,byte[] info,int size);
    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    static extern bool AssignProcessToJobObject(IntPtr job,IntPtr process);
    static bool BoundMemory() {
        // x64 JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_PROCESS_MEMORY
        if(IntPtr.Size!=8) return false;
        var job=CreateJobObject(IntPtr.Zero,IntPtr.Zero);
        var info=new byte[144];
        BitConverter.GetBytes(0x100).CopyTo(info,16);
        BitConverter.GetBytes(384L*1024*1024).CopyTo(info,112);
        return job!=IntPtr.Zero && SetInformationJobObject(job,9,info,info.Length)
               && AssignProcessToJobObject(job,new IntPtr(-1));
    }
    static T Await<T>(Windows.Foundation.IAsyncOperation<T> task) {
        foreach(var m in typeof(System.WindowsRuntimeSystemExtensions).GetMethods()) {
            if(m.Name=="AsTask" && m.IsGenericMethodDefinition && m.GetGenericArguments().Length==1 &&
               m.GetParameters().Length==1 && m.GetParameters()[0].ParameterType.Name.StartsWith("IAsyncOperation\u00601")) {
                var pending=(System.Threading.Tasks.Task<T>)m.MakeGenericMethod(typeof(T)).Invoke(null,new object[]{task});
                return pending.GetAwaiter().GetResult();
            }
        }
        throw new InvalidOperationException();
    }
    [MTAThread]
    static int Main(string[] args) {
        try {
            if(!BoundMemory()) return 4;
            var engine=OcrEngine.TryCreateFromLanguage(new Language("en-US")) ??
                       OcrEngine.TryCreateFromLanguage(new Language("en-GB"));
            if(engine==null) return 2;
            using(var memory=new MemoryStream()) {
                var input=Console.OpenStandardInput();
                byte[] buffer=new byte[32768];
                int n;
                while((n=input.Read(buffer,0,buffer.Length))>0) {
                    memory.Write(buffer,0,n);
                    if(memory.Length>4194304) return 3;
                }
                memory.Position=0;
                using(var src=new InMemoryRandomAccessStream()) {
                    using(var writer=new DataWriter(src)) {
                        writer.WriteBytes(memory.ToArray());
                        Await(writer.StoreAsync());
                        writer.DetachStream();
                    }
                    src.Seek(0);
                    if(args.Length==1 && args[0]=="--words") {
                        var decoder=Await(BitmapDecoder.CreateAsync(BitmapDecoder.PngDecoderId,src));
                        if(decoder.PixelWidth>2048 || decoder.PixelHeight>2048) return 3;
                        using(var pixels=Await(decoder.GetSoftwareBitmapAsync(BitmapPixelFormat.Bgra8,BitmapAlphaMode.Premultiplied))) {
                            var result=Await(engine.RecognizeAsync(pixels));
                            if(Math.Abs(result.TextAngle.GetValueOrDefault())>2) return 3;
                            int count=0;
                            foreach(var line in result.Lines) foreach(var word in line.Words) {
                                if(++count>150 || word.Text.Length>80) return 3;
                                var r=word.BoundingRect;
                                Console.WriteLine("{0} {1} {2} {3} {4}",(int)r.X,(int)r.Y,(int)r.Width,(int)r.Height,
                                    Convert.ToBase64String(Encoding.UTF8.GetBytes(word.Text)));
                            }
                        }
                        return 0;
                    }
                    var pdf=Await(PdfDocument.LoadFromStreamAsync(src));
                    if(pdf.IsPasswordProtected || pdf.PageCount<1 || pdf.PageCount>3) return 3;
                    int total=0;
                    for(uint i=0;i<pdf.PageCount;i++) {
                        using(var page=pdf.GetPage(i))
                        using(var png=new InMemoryRandomAccessStream()) {
                            var size=page.Size;
                            double side=Math.Max(size.Width,size.Height);
                            if(!(side>0 && side<=5000 && Math.Min(size.Width,size.Height)>=64)) return 3;
                            double scale=Math.Min(1600,OcrEngine.MaxImageDimension)/side;
                            var options=new PdfPageRenderOptions();
                            options.DestinationWidth=(uint)(size.Width*scale);
                            options.DestinationHeight=(uint)(size.Height*scale);
                            var action=page.RenderToStreamAsync(png,options);
                            while(action.Status==Windows.Foundation.AsyncStatus.Started) System.Threading.Thread.Sleep(10);
                            action.GetResults();
                            if(png.Size>12582912) return 3;
                            png.Seek(0);
                            var decoder=Await(BitmapDecoder.CreateAsync(png));
                            if(decoder.PixelWidth>1600 || decoder.PixelHeight>1600) return 3;
                            using(var bitmap=Await(decoder.GetSoftwareBitmapAsync(BitmapPixelFormat.Bgra8,BitmapAlphaMode.Premultiplied))) {
                                var result=Await(engine.RecognizeAsync(bitmap));
                                var lines=new System.Collections.Generic.List<string>();
                                foreach(var line in result.Lines) {
                                    total+=line.Text.Length;
                                    if(total>12000 || lines.Count>=300) return 3;
                                    lines.Add(line.Text);
                                }
                                Console.WriteLine(Convert.ToBase64String(Encoding.UTF8.GetBytes(String.Join("\n",lines))));
                            }
                        }
                    }
                }
            }
            return 0;
        } catch { return 1; }
    }
}
