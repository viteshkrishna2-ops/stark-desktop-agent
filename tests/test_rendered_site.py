import unittest
from unittest.mock import patch
from threading import Event
from site_search import parse_site, followup, search
from rendered_site import fetch, AssistantError

BASE="https://gallery.invalid/"
EXPAND="Render gallery.invalid then expand Hours then find opening hours"
LINK="Render gallery.invalid then follow Visit to gallery.invalid/visit/ then find opening hours"


class RenderScope(unittest.TestCase):
    def test_review_and_followup(self):
        for task in (EXPAND, LINK):
            old=parse_site(task)
            new=parse_site(followup("Now find tickets there",task))
            self.assertTrue(new.rendered)
            self.assertEqual((old.link,old.expand,old.target),(new.link,new.expand,new.target))
            self.assertEqual(new.phrase,"tickets")
            self.assertIn(old.target or old.expand,old.review())
        self.assertFalse(parse_site("On gallery.invalid find hours").rendered)

    def test_scope_rejections(self):
        for task in [LINK.replace("to gallery","to other"),LINK.replace("Visit","Login"),
                     LINK.replace("/visit/","/pay/"),LINK.replace("/visit/","/file.exe"),
                     EXPAND.replace("Hours","Submit"),EXPAND.replace("gallery.invalid","127.0.0.1")]:
            with self.subTest(task=task),self.assertRaises(AssistantError):
                parse_site(task)

    def test_stop(self):
        stop=Event()
        with patch("rendered_site.fetch") as http,self.assertRaises(AssistantError):
            search(parse_site(EXPAND),stop,lambda _:stop.set())
        http.assert_not_called()

    def test_private_and_mixed_dns(self):
        with patch("rendered_site.socket.getaddrinfo",return_value=[
                (2,1,6,"",("1.1.1.1",443)),(2,1,6,"",("127.0.0.1",443))]), \
             patch("rendered_site.socket.socket") as sock, self.assertRaises(AssistantError):
            fetch(BASE,lambda:None)
        sock.assert_not_called()

    def test_redirect_and_attachment(self):
        with patch("rendered_site.socket.getaddrinfo",return_value=[(2,1,6,"",("1.1.1.1",443))]), \
             patch("rendered_site.socket.socket") as sock, patch("rendered_site.ssl.create_default_context"), \
             patch("rendered_site.http.client.HTTPResponse") as response:
            r=response.return_value
            for status,headers in [(302,{}),(200,{"Content-Disposition":"attachment"}),(200,{"Location":"https://other.invalid/"})]:
                r.status=status
                r.getheader.side_effect=headers.get
                with self.assertRaises(AssistantError):
                    fetch(BASE,lambda:None)
            r.read1.assert_not_called()
            sock.return_value.__enter__.return_value.connect.assert_called_with(("1.1.1.1",443))
