"""Speculative decoding never grants permission to dispatch a partial recording."""
from concurrent.futures import Future
from threading import Event
import os
import sys
from unittest import TestCase
from unittest.mock import MagicMock, patch

import voice


def ready(value):
    result=Future()
    result.set_result(value)
    return result


class VoiceLatencyTests(TestCase):
    def record(self,values,cancel_at=None,finish_at=None):
        import numpy as np
        finish=Event()
        cancel=Event()
        device=MagicMock()
        stream=device.InputStream.return_value.__enter__.return_value
        def read(n):
            i=stream.read.call_count
            if i==cancel_at:
                cancel.set()
            if i==finish_at:
                finish.set()
            return np.full((n,1),values[i-1],np.float32),False
        stream.read.side_effect=read
        with patch.dict(os.environ,LOCAL_ASSISTANT_WHISPER_MODEL="."), \
                patch.dict(sys.modules,sounddevice=device), \
                patch.object(voice,"load_while_recording",return_value=ready(object())) as load, \
                patch.object(voice,"preview_silence",return_value=ready("preview")) as preview, \
                patch.object(voice,"recognize_samples",return_value="full recording") as full:
            result=voice.transcribe(finish,cancel,2)
            return result,stream.read.call_count,load,preview,full

    def test_full_silence_required(self):
        result,n,load,preview,full=self.record([.1]*6+[0]*24)
        self.assertEqual((result,n),("preview",30))
        load.assert_called_once()
        preview.assert_called_once()
        self.assertEqual(len(preview.call_args.args[1]),30*800)
        full.assert_not_called()

    def test_resume_rejects_preview_and_preserves_second_clause(self):
        blocks=[.1]*6+[0]*13+[.08]*4+[0]*24
        result,n,_,preview,full=self.record(blocks)
        self.assertEqual((result,n),("full recording",len(blocks)))
        self.assertTrue(preview.call_args.args[3].is_set())
        self.assertEqual(len(full.call_args.args[1]),n*800)

    def test_quiet_tail_noise_also_discards(self):
        result,_,_,preview,full=self.record([.1]*6+[0]*13+[.0015]+[0]*10)
        self.assertEqual(result,"full recording")
        self.assertTrue(preview.call_args.args[3].is_set())
        full.assert_called_once()

    def test_stop_discards_completed_preview(self):
        result,_,_,preview,full=self.record([.1]*6+[0]*20,cancel_at=20)
        self.assertEqual(result,"")
        self.assertTrue(preview.call_args.args[3].is_set())
        full.assert_not_called()

    def test_finish_uses_recorded_audio(self):
        result,n,_,preview,full=self.record([.1]*6+[0]*20,finish_at=20)
        self.assertEqual(result,"full recording")
        self.assertTrue(preview.call_args.args[3].is_set())
        self.assertEqual(len(full.call_args.args[1]),n*800)

    def test_cancel_during_model_load(self):
        cancel=Event()
        cancel.set()
        self.assertIsNone(voice.wait_for(Future(),cancel))
