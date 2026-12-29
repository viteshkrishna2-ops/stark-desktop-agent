using System;
using System.Runtime.InteropServices;
using System.Diagnostics;
using System.Threading;
using System.Windows.Forms;

class DraftTest {
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr CreateWindowEx(int ex,string cls,string text,int style,int x,int y,int w,int h,IntPtr parent,IntPtr menu,IntPtr module,IntPtr data);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr SendMessage(IntPtr h,int message,int w,string text);
    [STAThread]
    static int Main() {
        using(var form=new Form()) {
            IntPtr root=form.Handle;
            IntPtr edit=CreateWindowEx(0,"Edit","",0x50000004,0,0,300,160,root,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero);
            if(edit==IntPtr.Zero) return 2;
            int pid=Process.GetCurrentProcess().Id;
            int result=3;
            var worker=new Thread(delegate(){
                try {
                    if(DraftUI.Read(root,edit,pid,false)!="") return;
                    SendMessage(edit,0xC2,1,"Workshop");
                    if(DraftUI.Read(root,edit,pid,false)!="Workshop") return;
                    SendMessage(edit,0xC2,1,"\r\nRoom B");
                    string final=DraftUI.Read(root,edit,pid,false);
                    if(final!="Workshop\nRoom B") return;
                    try { DraftUI.Read(root,edit,pid+1,false); return; } catch(InvalidOperationException) {}
                    try { DraftUI.Read(root,edit,pid,true); return; } catch(InvalidOperationException) {}
                    Console.WriteLine("Verified hidden Win32 Edit, two UIA readbacks, stale PID and foreground refusal");
                    result=0;
                } catch(Exception e) { Console.WriteLine(e); }
            });
            worker.IsBackground=true;
            worker.SetApartmentState(ApartmentState.MTA);
            worker.Start();
            var start=Stopwatch.StartNew();
            while(worker.IsAlive && start.ElapsedMilliseconds<8000) {
                Application.DoEvents();
                Thread.Sleep(5);
            }
            return result;
        }
    }
}
