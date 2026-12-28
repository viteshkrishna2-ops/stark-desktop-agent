"""Real isolated Edge fixtures, using the unified goal parser."""
from threading import Event
from unified import plan
from web_session import Session, ReadGoalGrant

ROOT = "https://gallery.invalid/"
A, B = ROOT+"plan/", ROOT+"access/"
PAGES = {ROOT:'<a href="/plan/">Opening hours</a><a href="/access/">Wheelchair access</a>',
         A:'<p>Opening hours are noon to six.</p>',
         B:'<p>Wheelchair access via north ramp.</p>'}


def check():
    stop = Event()
    proposal = plan("Find opening hours and wheelchair access "+ROOT,stop)
    s = Session(proposal.task,proposal.urls,stop,fixtures=PAGES,headless=True)
    try:
        outcome = ReadGoalGrant(s).run(print)
        assert outcome.kind=="done" and s.attempts==5, outcome
        assert [p.url for p in s.pages]==[ROOT,A,B]
        for page in s.pages[1:]:
            quote = page.locator("p").inner_text()
            assert page.url+"\n"+quote in outcome.label
        print(outcome.label)
    finally:
        s.close()


if __name__=="__main__":
    check()
