using System;
using System.Speech.Recognition;
using System.Text;
using System.Threading;

class Speech {
    static int Main(string[] args) {
        Console.OutputEncoding = new UTF8Encoding(false);
        try {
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
