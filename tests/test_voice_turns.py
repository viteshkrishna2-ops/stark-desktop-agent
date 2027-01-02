"""Audio is synthetic. No real device, Windows speech process or external service."""
from concurrent.futures import Future
import os
from threading import Event
from unittest import TestCase
from unittest.mock import Mock,patch

import numpy as np
from conversation import Session,STOP
import desktop_control as dc
from session_voice import Audio, levels, quick
import voice
from voice_tasks import Action, Clarify, Memory, Scope, VoiceBrowser, plan
from web_plan import AssistantError


def ready(data):
    future=Future()
    future.set_result(data)
    return future


class RecognitionTests(TestCase):
    def test_soft_onset_needs_quiet_background(self):
        quiet=voice.SpeechEnd(soft=True)
        noisy=voice.SpeechEnd(soft=True)
        for _ in range(20):
            quiet.feed(.0001)
            noisy.feed(.001)
        for _ in range(4):
            quiet.feed(.0018)
            noisy.feed(.0018)
        self.assertTrue(quiet.started)
        self.assertFalse(noisy.started)
        self.assertFalse(any(quiet.feed(0) for _ in range(23)))
        self.assertTrue(quiet.feed(0))

    @patch("voice.configured_model",return_value="")
    @patch("voice.windows_speech")
    def test_missing_whisper_does_not_open_a_fallback_microphone(self,windows,model):
        self.assertRaises(RuntimeError,voice.transcribe,Event(),Event(),2,quick=quick)
        windows.assert_not_called()

    def test_language(self):
        for locale in ("en-IN","en_IN"):
            with patch.dict(os.environ,LOCAL_ASSISTANT_WHISPER_LANGUAGE=locale):
                self.assertEqual(voice.recognition_language(),"en")

    def test_noise_and_clipping(self):
        room=np.full((36,800),.004)
        speech=np.full((80,800),.05)
        floor,ratio=levels(room,speech)
        self.assertGreater(ratio,15)
        gate=voice.SpeechEnd(floor)
        for _ in range(50):
            gate.feed(.007)
        self.assertFalse(gate.started)
        for _ in range(4):
            gate.feed(.02)
        self.assertTrue(gate.started)
        for phrase in (room,np.zeros_like(room),np.ones_like(room)):
            self.assertRaises(AssistantError,levels,room,phrase)

    def test_quick_recognition_cannot_dispatch_controls(self):
        with patch("session_voice.speech",side_effect=["open Tutorial","submit","do not stop","stop",OSError()]):
            for expected in ("","","","stop",""):
                self.assertEqual(quick(np.zeros(800),Event()).result(2),expected)

    def decode(self,blocks,cancel_at=None):
        stream=Mock()
        cancel=Event()
        def read(n):
            i=stream.read.call_count
            if i==cancel_at:
                cancel.set()
            return np.full((n,1),blocks[i-1],np.float32),False
        stream.read.side_effect=read
        with patch.dict(os.environ,LOCAL_ASSISTANT_WHISPER_MODEL=".",LOCAL_ASSISTANT_WHISPER_LANGUAGE="en-IN"), \
                patch("sounddevice.InputStream") as inp, \
                patch("voice.load_while_recording",return_value=ready(object())), \
                patch("voice.recognize_samples",return_value="entire utterance") as full:
            inp.return_value.__enter__.return_value=stream
            short=Mock(return_value=ready("double that"))
            text=voice.transcribe(Event(),cancel,5,quick=short)
            self.assertTrue(short.call_args.args[1].is_set())
            return text,stream.read.call_count,full

    def test_fast_result_waits_for_complete_turn(self):
        text,count,full=self.decode([.2]*8+[0]*24)
        self.assertEqual((text,count),("double that",32))
        full.assert_not_called()

    def test_resumed_speech_or_stop_invalidates_shortcut(self):
        text,count,full=self.decode([.2]*8+[0]*15+[.08]*3+[0]*24)
        self.assertEqual((text,count),("entire utterance",50))
        full.assert_called_once()
        self.assertEqual(self.decode([.2]*8+[0]*24,20)[0],"")


class Turns(TestCase):
    def setUp(self):
        self.key=Event()
        self.modes=[]
        self.audio=Audio(self.key,self.modes.append)

    @patch("session_voice.speech")
    def test_listening_during_speech_is_opt_in(self,speech):
        self.audio.speak("Result.")
        self.assertEqual(speech.call_args.args[0],"say")
        self.assertFalse(self.modes)
        self.audio.interrupt=True
        speech.return_value="listen"
        self.audio.speak("Result.")
        self.assertTrue(self.audio.cut.is_set())
        self.assertFalse(self.key.is_set())
        self.assertEqual(self.modes,["interrupt","off"])
        with patch("voice.transcribe",return_value="What was that?"):
            self.assertEqual(self.audio.listen(10),"What was that?")
        self.assertFalse(self.audio.cut.is_set())
        self.assertEqual(self.modes[-2:],["listen","off"])

    @patch("session_voice.speech",return_value="stop")
    def test_spoken_stop_during_speech(self,speech):
        self.audio.interrupt=True
        self.audio.speak("The page says hello.")
        self.assertEqual(self.modes,["interrupt","off"])
        self.assertTrue(self.key.is_set())
        self.audio.say("Another step.")
        speech.assert_called_once()

    def test_capture_cancellation(self):
        def cancel(mode):
            self.key.set()
        self.audio.indicator=cancel
        with patch("sounddevice.InputStream") as device:
            self.assertRaises(AssistantError,self.audio.calibrate)
            device.assert_not_called()

    @patch("session_voice.speech",side_effect=["","wake"])
    def test_calibration_retries_only_on_a_miss_and_keeps_no_audio(self,speech):
        before=set(vars(self.audio))
        with patch.object(self.audio,"capture",side_effect=[np.zeros((36,800)),np.full((80,800),.03)]):
            db,wake=self.audio.calibrate()
        self.assertTrue(wake and self.audio.alternate)
        self.assertEqual(set(vars(self.audio)),before)
        self.assertEqual([c.args[0] for c in speech.call_args_list],["wake-pcm","wake-pcm-alt"])
        self.assertFalse(any(isinstance(value,(bytes,np.ndarray)) for value in vars(self.audio).values()))

    @patch("desktop_control.last_input",return_value=3)
    @patch("desktop_control.foreground",return_value=22)
    def test_check_does_not_execute_or_post_transcript(self,focus,last):
        events=[]
        session=Session(Scope(),22,self.key,lambda *event:events.append(event))
        session.audio=Mock(floor=.002,alternate=True)
        session.audio.calibrate.return_value=(25,True)
        session.audio.listen.return_value="Open Tutorial in a new tab."
        with patch.object(session,"handle") as handle:
            session.mic_check()
        handle.assert_not_called()
        self.assertEqual(len(events),1)
        self.assertEqual(events[0][0],"checked")
        self.assertFalse(events[0][1][-1])
        self.assertNotIn("Tutorial",str(events))

    @patch("desktop_control.last_input",return_value=3)
    @patch("desktop_control.foreground",return_value=22)
    def test_interruption_during_progress_skips_remaining_steps(self,focus,last):
        session=Session(Scope(site="https://example.org/"),22,self.key,Mock())
        session.browser=Mock()
        session.audio=Mock()
        def interrupt(text):
            session.cut.set()
            return "The page says tutorial."
        session.browser.perform.side_effect=interrupt
        session.handle("find tutorial then scroll down")
        session.browser.perform.assert_called_once_with("find tutorial")


class FollowUps(TestCase):
    def setUp(self):
        self.memory=Memory()
        self.scope=Scope((dc.Target(14,5,8,"msinfo32.exe","System Information"),),"https://example.org/")

    def goal(self,text):
        return plan(text,self.scope,self.memory)[0]

    def test_polite_and_short_phrases(self):
        self.assertEqual(self.goal("Kindly tell me how much is seven into six?"),Action("number",42))
        self.memory.number=42
        for phrase,n in (("And now, add five to this.",47),("Minus seven.",35),("Into two.",84),
                         ("Can you please double the result?",84),("Multiply by three.",126)):
            self.assertEqual(self.goal(phrase),Action("number",n))
        self.memory.remember("That's 42.")
        self.assertEqual(self.goal("Tell me once again, please.").payload,"That's 42.")
        for phrase in ("Kindly stop.","Hey, Stark, stop!","Stop, please."):
            self.assertIsNotNone(STOP.fullmatch(phrase))

    def test_context_does_not_increase_authority(self):
        self.memory.remember("Showing Display.",0)
        self.assertEqual(self.goal("And now, do the same for printers.").kind,"desktop")
        self.memory.remember("Tab two.","browser")
        self.assertEqual(self.goal("Take me back to the first one."),Action("browser","switch to the first tab"))
        self.assertEqual(self.goal("Back to the previous tab.").payload,"switch to previous tab")
        for text in ("Kindly submit the form.", "Please don't open Tutorial.", "Send it now."):
            self.assertRaises(Clarify,self.goal,text)
        self.assertRaises(Clarify,plan,"Back to the previous tab.",Scope(shared=True),self.memory)
        browser=VoiceBrowser(Mock(shared=True,stop=Event()))
        browser.previous=1
        self.assertRaises(Clarify,browser.perform,"switch to previous tab")
