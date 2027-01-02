"""Offline routing and isolation checks. No browser launch, access to accounts or microphone."""
from threading import Event
from unittest import TestCase
from unittest.mock import patch, Mock

import chrome_launch as chrome
import voice_tasks as voice
from dialogue import Dialogue
from unified import plan
from web_plan import AssistantError


class LandingTests(TestCase):
    def test_same_voice_and_typed_landing(self):
        expected=chrome.Launch("https://web.whatsapp.com/")
        for text in ("open chrome and open web whatsapp","Open Chrome, then go to WhatsApp Web.",
                     "Could you open WhatsApp Web in Google Chrome?","Open Web Whats App"):
            with self.subTest(text=text):
                self.assertEqual(plan(Dialogue().resolve(text),Event()),expected)
                action,=voice.plan(text,voice.Scope(shared=True),voice.Memory())
                self.assertEqual(action.kind,"chrome_review")
                self.assertEqual(chrome.parse_launch(action.payload),expected)

    def test_distinct_destinations(self):
        self.assertEqual(chrome.parse_launch("open Chrome"),chrome.Launch(""))
        self.assertEqual(chrome.parse_launch("open public Python docs").url,"https://docs.python.org/3/")
        self.assertIsNone(chrome.parse_launch("open Python"))
        self.assertEqual(voice.plan("open Calculator",voice.Scope(),voice.Memory())[0].kind,"review")
        self.assertEqual(voice.plan("How are you?",voice.Scope(),voice.Memory())[0].kind,"reply")

    def test_no_guess_or_follow_on_authority(self):
        for text in ("don't open Chrome","open chrome and open another website",
                     "open WhatsApp Web then read messages","open whatsapp web and message someone",
                     "open web whatsapp and log in","open Chrome and open Python docs or Wikipedia",
                     "open web whatsapp.evil.invalid","open chrome and go to http://localhost"):
            with self.subTest(text=text):
                self.assertIsNone(chrome.parse_launch(text))
                with self.assertRaises(AssistantError):
                    voice.plan(text,voice.Scope(),voice.Memory())
        with self.assertRaises(AssistantError):
            Dialogue().resolve("open WhatsApp Web then send a message")

    def test_verified_destination_only(self):
        d=Dialogue("open WhatsApp Web")
        d.finished("Verified Google Chrome at https://docs.python.org/3/")
        self.assertFalse(d.result)
        d.finished("Verified Google Chrome at https://web.whatsapp.com/")
        self.assertIn("web.whatsapp.com",d.resolve("what was the result?"))

    @patch("chrome_launch.executable")
    def test_cancel_and_unknown_destination_do_not_launch(self,exe):
        token=Event()
        token.set()
        result=Mock()
        chrome.open_window(chrome.Launch(""),token,Event(),result)
        self.assertIn("stopped",result.call_args.args[0])
        chrome.open_window(chrome.Launch("https://example.invalid/"),Event(),Event(),result)
        self.assertIn("Unknown",result.call_args.args[0])
        exe.assert_not_called()

    @patch.dict("os.environ",{},clear=True)
    def test_missing_chrome(self):
        with self.assertRaisesRegex(AssistantError,"Program Files"):
            chrome.executable()

    @patch("chrome_launch.public_only")
    @patch("chrome_launch.executable")
    @patch("chrome_launch.verify_browser")
    @patch("browser_live.playwright")
    def test_reject_redirect_and_failure(self,driver,verify,exe,resolve):
        browser=driver.return_value.__enter__.return_value.chromium.launch.return_value
        context=browser.new_context.return_value
        page=context.new_page.return_value
        context.pages=[page]
        job=chrome.Launch(chrome.WHATSAPP)
        for code,url in [(200,"https://example.invalid/"),(503,job.url)]:
            page.goto.return_value=Mock(status=code,url=url)
            done=Mock()
            chrome.open_window(job,Event(),Event(),done)
            self.assertNotIn("Verified",done.call_args.args[0])
        self.assertEqual(browser.close.call_count,2)
        page.content.assert_not_called()
        page.evaluate.assert_not_called()
