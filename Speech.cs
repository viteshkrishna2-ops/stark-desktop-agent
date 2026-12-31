using System;
using System.Speech.Recognition;
using System.Speech.Synthesis;
using System.Text;
using System.Threading;

class Speech {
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

    static int Wake(string sample) {
        using(var ear=new SpeechRecognitionEngine(new System.Globalization.CultureInfo("en-US")))
        using(var done=new ManualResetEvent(false)) {
            var choices=new Choices("hey stark","hey mark","hey start","hey stop","hey smart",
                                    "hey spark","hey star","hey stack","okay stark","hello stark");
            ear.LoadGrammar(new Grammar(new GrammarBuilder(choices) { Culture=ear.RecognizerInfo.Culture }));
            bool hit=false;
            ear.SpeechRecognized+=(s,e)=>{
                if(sample!=null) Console.Error.WriteLine(e.Result.Text+" "+e.Result.Confidence);
                if(e.Result.Confidence>=0.78f &&
                   String.Equals(e.Result.Text,"hey stark",StringComparison.OrdinalIgnoreCase)) {
                    hit=true;
                    ear.RecognizeAsyncStop();
                }
            };
            ear.RecognizeCompleted+=(s,e)=>done.Set();
            if(sample!=null) ear.SetInputToWaveFile(sample);
            else ear.SetInputToDefaultAudioDevice();
            ear.RecognizeAsync(RecognizeMode.Multiple);
            if(!done.WaitOne(300000))return 1;
            if(hit)Console.WriteLine("wake");
            return hit || sample!=null?0:1;
        }
    }
    static int Main(string[] args) {
        Console.InputEncoding = new UTF8Encoding(false);
        Console.OutputEncoding = new UTF8Encoding(false);
        try {
            if(args.Length==1 && (args[0]=="say" || args[0]=="render"))
                return Say(args[0]=="render");
            if(args.Length==1 && args[0]=="wake") return Wake(null);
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
