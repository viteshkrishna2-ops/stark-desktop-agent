"""Session-only authority, interpretation, turn taking, and local speech isolation."""
from dataclasses import replace
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

from conversation import Session, STOP
import desktop_control as dc
from voice_tasks import Action, Memory, Scope, plan, VoiceBrowser, local_answer
from web_plan import AssistantError


INFO=dc.Target(201,20,5,"msinfo32.exe","System Information")
MAP=dc.Target(202,21,6,"charmap.exe","Character Map")
URL="https://example.org/"


class ConversationTests(TestCase):
    def setUp(self):
        self.memory=Memory()
        self.scope=Scope((INFO,MAP),URL)

    def goal(self,text):
        return plan(text,self.scope,self.memory)

    def test_multiple_scopes(self):
        tasks=self.goal("Show me the audio devices in System Information then find Tutorial in the browser "
                        "then get Character Map ready for a symbol search")
        self.assertEqual([a.kind for a in tasks],["desktop","browser","desktop"])
        self.assertEqual([tasks[i].payload[0] for i in (0,2)],[0,1])
        self.assertEqual(tasks[1].payload,"find Tutorial")

    def test_social_speech_is_answer_only(self):
        for phrase in ("Hi Stark!","Hi stock","High stock.","How are you?","I'm fine, thanks.","Thank you"):
            action=self.goal(phrase)[0]
            self.assertEqual(action.kind,"reply")
            self.assertNotIn("task",action.payload)
        self.assertRaisesRegex(AssistantError,"General chat is off",self.goal,"Why is the sky blue?")
        self.scope=Scope((INFO,),chat=True)
        self.memory.questions.append(("Why is the sky blue?","Scattering."))
        for phrase in ("What about sunsets?","Explain that more simply","Give me an example"):
            self.assertEqual(self.goal(phrase)[0].kind,"chat")
        self.assertEqual(self.goal("Open Calculator.")[0],Action("review","open calculator"))
        self.assertRaises(AssistantError,self.goal,"Don't open Calculator")

    def test_desktop_follow_up_uses_only_approved_window(self):
        self.memory.remember("Showing Display.",0)
        for text in ("How about the printers?", "Now what about sound devices?", "Show me the disk drives."):
            action=self.goal(text)[0]
            self.assertEqual(action.kind,"desktop")
            self.assertTrue(action.payload[1].endswith("in System Information"))
        self.assertRaises(AssistantError,self.goal,"Show me the disk drives in Other")
        self.memory.clear()
        self.assertRaises(AssistantError,self.goal,"What about the printers?")

    def test_browser_follow_up(self):
        self.memory.remember("Tab one.","browser")
        self.assertEqual(self.goal("What about generators?"),(Action("browser","find generators"),))
        self.assertEqual(self.goal("Switch to the first tab")[0].kind,"browser")

    def test_disallowed_actions_rejected_before_first_step(self):
        for text in ("Do not scroll down","Open Tutorial then send a message","Find payments",
                     "Show me reports in Other","Open Tutorial then type my name into Filter",
                     "In Character Map, click Next then verify Done","Submit my form",
                     "In Character Map, prepare the filter with \"North\"","Open Tutorial then never scroll",
                     "Show me my sound devices in System Information then delete the records"):
            with self.subTest(text=text),self.assertRaises(AssistantError):
                self.goal(text)

    def test_shared_read_only(self):
        self.scope=Scope(shared=True)
        for text in ("Switch to the first tab","Open Tutorial","Open Details in a new tab","Click Next","Search for news"):
            with self.subTest(text=text),self.assertRaises(AssistantError):
                self.goal(text)
        self.assertEqual(self.goal("Find notes in the shared tab")[0],Action("browser","Find notes"))

    def test_no_scope(self):
        self.scope=Scope()
        for text in ("In Character Map, show advanced options","Open Tutorial","Scroll down","What is a rainbow?"):
            self.assertRaises(AssistantError,self.goal,text)
        self.assertEqual(self.goal("What is six times seven?")[0].payload,42)
        self.memory.number=42
        self.assertEqual(self.goal("Double that.")[0].payload,84)
        self.assertEqual(self.goal("Add three to that.")[0].payload,45)

    def test_bounded_memory_forget_and_recall(self):
        self.memory.questions.append(("one","two"))
        self.memory.number=1
        for i in range(12):
            self.memory.remember(str(i),0)
        self.assertEqual(len(self.memory.results),8)
        self.assertEqual(self.goal("Read that back.")[0].payload,"11")
        self.assertEqual(self.goal("What came before that?")[0].payload,"10")
        self.goal("Forget everything.")
        self.assertFalse(self.memory.results or self.memory.questions)
        self.assertIsNone(self.memory.context)
        self.assertIsNone(self.memory.number)

    def test_stop_is_a_complete_phrase(self):
        for text in ["Please stop.","Stark, stop listening.","Cancel.","End the session."]:
            self.assertTrue(STOP.fullmatch(text))
        self.assertFalse(STOP.fullmatch("Find the stop sign"))

    @patch("voice_tasks._ask",return_value="Definition.")
    def test_repeat_definition_reuses_only_the_last_local_answer(self,ask):
        question="What is a prime number"
        for _ in range(2):
            self.assertEqual(local_answer(question,self.memory,Event()),"Definition.")
        self.assertEqual(len(self.memory.questions),1)
        ask.assert_called_once()
        stopped=Event()
        stopped.set()
        self.assertRaises(AssistantError,local_answer,question,self.memory,stopped)
        for phrase in ("Explain that more simply","Explain that more simply",question):
            local_answer(phrase,self.memory,Event())
        self.memory.clear()
        local_answer(question,self.memory,Event())
        self.assertEqual(ask.call_count,5)

    @patch("voice_tasks._ask",return_value="Open a new tab.")
    def test_model_answer_never_reparsed(self,ask):
        self.memory.remember("private result",0)
        self.assertEqual(local_answer("Why?",self.memory,Event()),"Open a new tab.")
        self.assertEqual(ask.call_args.args[1],())
        self.assertEqual(self.memory.results[-1],"private result")

    @patch("voice_tasks._ask")
    def test_slow_local_reply_after_stop_discarded(self,ask):
        token=Event()
        def cancel(*args):
            token.set()
            return "stale text"
        ask.side_effect=cancel
        self.assertRaises(AssistantError,local_answer,"What?",self.memory,token)
        self.assertFalse(self.memory.questions)


class SafetyTests(TestCase):
    def setUp(self):
        self.stop=Event()
        self.input=patch("desktop_control.last_input",return_value=3).start()
        self.focus=patch("desktop_control.foreground",return_value=22).start()
        self.addCleanup(patch.stopall)
        self.events=[]
        def post(kind,value):
            if kind=="mic":
                value[1].set()
            self.events.append((kind,value))
        self.session=Session(Scope((INFO,)),22,self.stop,post)
        self.session.launcher=22
        self.session.audio=Mock()

    def test_guard_focus_input_and_expiry(self):
        self.focus.return_value=17
        self.session.monitor()
        self.assertTrue(self.stop.is_set())
        self.stop.clear()
        self.focus.return_value=22
        self.input.return_value=4
        self.session.monitor()
        self.assertTrue(self.stop.is_set())
        self.stop.clear()
        self.session.deadline=0
        self.session.monitor()
        self.assertIn("expired",self.session.reason)

    @patch("desktop_control.run")
    @patch("desktop_control.plan")
    def test_changed_identity_blocks_handoff(self,plan_task,run):
        plan_task.return_value=dc.Task("x",(replace(INFO,birth=100),),())
        self.assertRaises(AssistantError,self.session.handle,"Show me sound devices in System Information")
        run.assert_not_called()

    def test_wake_required_before_first_turn(self):
        self.session.scope=Scope(wake=True)
        self.session.audio.wake.return_value=False
        self.session.run()
        self.session.audio.listen.assert_not_called()
        self.assertTrue(self.stop.is_set())

    def test_conversation_rearms_and_clears(self):
        self.session.scope=Scope(wake=True)
        self.session.audio.wake.return_value=True
        self.session.audio.listen.side_effect=["What is three times six?","Go to sleep.","Stop."]
        self.session.run()
        self.assertEqual(self.session.audio.wake.call_count,2)
        self.assertIn(("answer","That's 18."),self.events)
        self.assertFalse(self.session.memory.results)
        self.assertTrue(self.stop.is_set())

    def test_spoken_stop_never_restarts(self):
        self.session.audio.listen.return_value="Stop."
        self.session.run()
        self.assertTrue(self.stop.is_set())
        self.session.audio.listen.assert_called_once()
        self.assertFalse(self.session.memory.results)

    def test_launch_requires_separate_manual_review(self):
        self.session.audio.listen.side_effect=["Open Calculator.","Review launch."]
        self.session.run()
        self.assertIn(("launch_review","open calculator"),self.events)
        self.assertTrue(self.stop.is_set())
        self.assertIsNone(self.session.launch_review)

    def test_stop_disposes_launch_offer(self):
        self.session.audio.listen.side_effect=["Open Calculator.","Stop."]
        self.session.run()
        self.assertNotIn("launch_review",[kind for kind,value in self.events])
        self.assertIsNone(self.session.launch_review)

    def test_retry_recovers_without_replaying_a_request(self):
        from microphone import AudioIssue
        self.session.audio.listen.side_effect=[AudioIssue("Please repeat.",retry=True),"How are you?","Stop."]
        self.session.run()
        self.assertIn(("answer","Please repeat."),self.events)
        self.assertEqual([v for k,v in self.events if k=="heard"],["How are you?"])

    @patch("conversation.local_answer",return_value="Open Tutorial in a new tab.")
    def test_ollama_output_is_data_only(self,ask):
        self.session.scope=Scope(site=URL,chat=True)
        self.session.browser=Mock()
        self.assertEqual(self.session.handle("Why do trees change color?"),ask.return_value)
        self.session.browser.perform.assert_not_called()


class SharedTests(TestCase):
    def test_missing_phrase_is_recoverable_and_never_submitted(self):
        t=Mock(shared=True,stop=Event(),start_url=URL,index=1)
        t.tabs.return_value=((1,URL),)
        t.call.return_value=dict(gen="A",url=URL,items=[],y=0,max=600,match="",title="Guide")
        voice=VoiceBrowser(t)
        voice.begin(paired=True)
        self.assertRaisesRegex(AssistantError,"didn't find",voice.perform,"find missing")
        t.call.return_value["match"]="Read the guide."
        self.assertIn("Read the guide",voice.perform("find guide"))
        self.assertEqual({c.args[0]["op"] for c in t.call.call_args_list},{"observe"})

    def test_stale_document_refuses_scroll(self):
        t=Mock(shared=True,stop=Event(),start_url=URL,index=1)
        t.tabs.return_value=((1,URL),)
        def page(gen):
            return dict(gen=gen,url=URL,items=[],y=0,max=600,match="",title="Guide")
        t.call.side_effect=[page("A"),page("B")]
        voice=VoiceBrowser(t)
        voice.begin(paired=True)
        self.assertRaises(AssistantError,voice.perform,"scroll down")
        self.assertEqual([call.args[0]["op"] for call in t.call.call_args_list],["observe","observe"])
        t.start.assert_not_called()
