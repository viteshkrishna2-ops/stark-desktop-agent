using System;
using System.IO;
using System.Speech.AudioFormat;
using System.Speech.Recognition;
using System.Speech.Synthesis;
using System.Text;
using System.Threading;

class Speech {
    static readonly SpeechAudioFormatInfo Format=new SpeechAudioFormatInfo(
        16000,AudioBitsPerSample.Sixteen,AudioChannel.Mono);
    static SpeechRecognitionEngine Listener(bool interrupt,bool alternate) {
        var ear=new SpeechRecognitionEngine(new System.Globalization.CultureInfo("en-US"));
        // Competing phrases give the recognizer a way to reject similar sounds.
        var choices=new Choices("hey stark","hey mark","hey start","hey stop","hey smart",
            "hey spark","hey star","hey stack",alternate?"hey stork":"hey stock",
            "stark listen","stark","okay stark","hello stark");
        if(interrupt)choices.Add("stark stop","stop","start",
                                 "stop talking","start talking","hello","next");
        ear.LoadGrammar(new Grammar(new GrammarBuilder(choices) { Culture=ear.RecognizerInfo.Culture }));
        return ear;
    }

    static MemoryStream Sample() {
        var stream=new MemoryStream();
        Console.OpenStandardInput().CopyTo(stream);
        if(stream.Length==0 || stream.Length>512000)throw new InvalidDataException();
        stream.Write(new byte[24000],0,24000);
        stream.Position=0;
        return stream;
    }

    static bool Match(RecognitionResult r) {
        return r.Confidence>=.78f && r.Text=="hey stark";
    }

    // No action verbs. Accept only a single high-confidence complete turn.
    static int Quick() {
        using(var sample=Sample())
        using(var ear=new SpeechRecognitionEngine(new System.Globalization.CultureInfo("en-US"))) {
            var choices=new Choices("stop","cancel","go to sleep","repeat that","say that again",
                "what was the result","what was the answer","what came before that","what did you say",
                "double that","double it","triple that","what time is it","what day is it",
                "start","stock","top","keep going","what about that","open","scroll","show me","do not stop");
            ear.LoadGrammar(new Grammar(new GrammarBuilder(choices) { Culture=ear.RecognizerInfo.Culture }));
            ear.SetInputToAudioStream(sample,Format);
            var r=ear.Recognize();
            if(r!=null && r.Confidence>=(r.Text=="stop"?.75f:.78f) &&
               r.Audio.AudioPosition.TotalSeconds<.35 &&
               (r.Audio.AudioPosition+r.Audio.Duration).TotalSeconds>=((sample.Length-24000)/32000.0)-.32 &&
               ear.Recognize()==null)
                Console.WriteLine(r.Text);
        }
        return 0;
    }

    // Pace a silent test render so the test can interrupt a real SpeakAsync.
    class TestSpeaker : MemoryStream {
        public readonly ManualResetEvent Started=new ManualResetEvent(false);
        public override void Write(byte[] data,int offset,int count) {
            if(count>0)Started.Set();
            Thread.Sleep(Math.Min(80,count/32));
            base.Write(data,offset,count);
        }
        protected override void Dispose(bool disposing) {
            if(disposing)Started.Dispose();
            base.Dispose(disposing);
        }
    }

    static int Duplex(bool test,bool alternate) {
        string line=test?"I'm reading back the results of this session. You can interrupt this sentence.":Console.ReadLine();
        if(String.IsNullOrWhiteSpace(line) || line.Length>420)return 1;
        using(var done=new ManualResetEvent(false))
        using(var output=new TestSpeaker())
        using(var voice=new SpeechSynthesizer())
        using(var ear=Listener(true,alternate)) {
            voice.Rate=2;
            string command=null;
            bool failed=false;
            if(test) {
                voice.SetOutputToAudioStream(output,Format);
                ear.SetInputToAudioStream(Sample(),Format);
            } else {
                voice.SetOutputToDefaultAudioDevice();
                ear.SetInputToDefaultAudioDevice();
            }
            ear.SpeechRecognized+=(s,e)=>{
                var r=e.Result;
                if(r.Confidence<.75f)return;
                if(r.Text=="stop" || r.Text=="stark stop")Interlocked.Exchange(ref command,"stop");
                else if(Match(r) || r.Text=="stark listen")Interlocked.CompareExchange(ref command,"listen",null);
                else return;
                done.Set();
            };
            ear.RecognizeCompleted+=(s,e)=>{
                if(e.Error!=null || !test) { failed=true; done.Set(); }
            };
            voice.SpeakCompleted+=(s,e)=>{ if(e.Error!=null)failed=true; done.Set(); };
            if(test) {
                voice.SpeakAsync(line);
                if(!output.Started.WaitOne(4000))return 1;
                ear.RecognizeAsync(RecognizeMode.Multiple);
            } else {
                ear.RecognizeAsync(RecognizeMode.Multiple);
                voice.SpeakAsync(line);
            }
            if(!done.WaitOne(41000))return 1;
            if(command!=null || failed)voice.SpeakAsyncCancelAll();
            if(failed)return 1;
            if(command!=null)Console.WriteLine(command);
        }
        return 0;
    }

    static int Say(bool test) {
        string line=Console.ReadLine();
        if(String.IsNullOrWhiteSpace(line) || line.Length>420) return 1;
        using(var voice=new SpeechSynthesizer()) {
            voice.Rate=2;
            // Plain text only. The audio test never opens a speaker or writes a file.
            if(test) {
                using(var wave=new System.IO.MemoryStream()) {
                    voice.SetOutputToWaveStream(wave);
                    voice.Speak(line);
                    voice.SetOutputToNull();
                    if(wave.Length<=44)return 1;
                    Console.WriteLine(wave.Length);
                }
            } else {
                voice.SetOutputToDefaultAudioDevice();
                voice.Speak(line);
            }
        }
        return 0;
    }

    static int Wake(string sample,bool pcm=false,bool alternate=false) {
        using(var done=new ManualResetEvent(false))
        using(var ear=Listener(false,alternate)) {
            bool hit=false;
            ear.SpeechRecognized+=(s,e)=>{
                if(sample!=null) Console.Error.WriteLine(e.Result.Text+" "+e.Result.Confidence);
                if(Match(e.Result)) {
                    hit=true;
                    ear.RecognizeAsyncStop();
                }
            };
            ear.RecognizeCompleted+=(s,e)=>done.Set();
            if(pcm) ear.SetInputToAudioStream(Sample(),Format);
            else if(sample!=null) ear.SetInputToWaveFile(sample);
            else ear.SetInputToDefaultAudioDevice();
            ear.RecognizeAsync(RecognizeMode.Multiple);
            if(!done.WaitOne(300000))return 1;
            if(hit)Console.WriteLine("wake");
            return hit || pcm || sample!=null?0:1;
        }
    }
    static int Main(string[] args) {
        Console.InputEncoding = new UTF8Encoding(false);
        Console.OutputEncoding = new UTF8Encoding(false);
        try {
            if(args.Length==1 && args[0]=="quick")return Quick();
            if(args.Length==1) {
                bool alternate=args[0].EndsWith("-alt",StringComparison.Ordinal);
                string mode=alternate?args[0].Substring(0,args[0].Length-4):args[0];
                if(mode=="wake-pcm" || mode=="wake")return Wake(null,mode=="wake-pcm",alternate);
                if(mode=="duplex" || mode=="duplex-test")return Duplex(mode=="duplex-test",alternate);
            }
            if(args.Length==1 && (args[0]=="say" || args[0]=="render"))
                return Say(args[0]=="render");
            if(args.Length==2 && args[0]=="wake-test") return Wake(args[1]);
            using (var engine = new SpeechRecognitionEngine())
            using (var done = new ManualResetEvent(false)) {
                engine.LoadGrammar(new DictationGrammar());
                if (args.Length == 1 && args[0] == "check") {
                    Console.WriteLine(engine.RecognizerInfo.Name);
                    return 0;
                }
                if (args.Length == 2 && args[0] == "sample")
                    engine.SetInputToWaveFile(args[1]);
                else if (args.Length == 0)
                    engine.SetInputToDefaultAudioDevice();
                else return 1;
                engine.SpeechRecognized += (s, e) => Console.WriteLine(e.Result.Text);
                engine.RecognizeCompleted += (s, e) => done.Set();
                engine.RecognizeAsync(RecognizeMode.Multiple);
                if (args.Length == 0) {
                    Console.ReadLine();
                    engine.RecognizeAsyncStop();
                }
                return done.WaitOne(8000) ? 0 : 1;
            }
        } catch (Exception e) {
            Console.Error.WriteLine(e.Message);
            return 1;
        }
    }
}
