from dataclasses import replace
from threading import Event
from unittest import TestCase
from unittest.mock import Mock
from web_plan import AssistantError, View, Choice, options
from web_session import Session, ReadGoalGrant

ROOT="https://example.org/"
CHILD=ROOT+"docs/"
VIEW=View(ROOT,0,(ROOT,),"one",0,300,"Guide",(
    ("a","Docs",CHILD,""),("a","External","https://elsewhere.org/docs/",""),
    ("a","Login",ROOT+"login/",""),("a","Unsafe query",ROOT+"page?q=x",""),
    ("search","Search","",""),),excerpts=("Guide to the library",))

class TestReadGoal(TestCase):
    def test_discover_exact_host_only(self):
        choices=options("Find library details",(ROOT,),VIEW,True)
        self.assertEqual([c.text for c in choices if c.kind=="discover"],[CHILD])
        self.assertFalse(any(c.kind=="fill" for c in choices))
        self.assertFalse(any(c.kind=="discover" for c in options("Find library details",(ROOT,),VIEW)))
        self.assertEqual([c.text for c in choices if c.kind=="evidence"],["Guide to the library"])

    def test_max_pages(self):
        state=replace(VIEW,pages=(ROOT,ROOT+"one/",ROOT+"two/",ROOT+"three/"))
        self.assertFalse(any(c.kind=="discover" for c in options("read",(ROOT,),state,True)))

    def fake(self):
        stop=Event()
        s=Session("Read the library guide",(ROOT,),stop,fixtures={ROOT:"",CHILD:""})
        after=replace(VIEW,url=CHILD,pages=(ROOT,CHILD),tab=1,excerpts=("The library opens on Monday.",))
        s.start=Mock(return_value=VIEW)
        s.observe=Mock(side_effect=[VIEW,after])
        link=Choice("discover","Read same-host link Docs: "+CHILD,0,CHILD)
        evidence=Choice("evidence","Read observed excerpt: "+after.excerpts[0],text=after.excerpts[0])
        def plan():
            step=[link,evidence][s.execute.call_count]
            s.review=([VIEW,after][s.execute.call_count],step)
            return step
        s.plan=Mock(side_effect=plan)
        s.execute=Mock(side_effect=[after,after])
        return s

    def test_two_step_verified_evidence(self):
        s=self.fake(); grant=ReadGoalGrant(s)
        result=grant.run(Mock())
        self.assertIn("Monday",result.label)
        self.assertIn(CHILD,result.label)
        self.assertEqual(s.execute.call_count,2)
        self.assertIsNone(s.review)
        self.assertFalse(s.explore)
        with self.assertRaises(AssistantError): grant.run(Mock())

    def test_unapproved_action(self):
        s=self.fake()
        step=Choice("fill","type",4,"test")
        def plan():
            s.review=(VIEW,step)
            return step
        s.plan=Mock(side_effect=plan)
        with self.assertRaises(AssistantError): ReadGoalGrant(s).run(Mock())
        s.execute.assert_not_called()

    def test_stop(self):
        s=self.fake(); s.stop.set()
        with self.assertRaises(AssistantError): ReadGoalGrant(s).run(Mock())
        s.start.assert_not_called()

    def test_no_unverified_success(self):
        s=self.fake(); s.plan=Mock(return_value=Choice("done","Stop: goal appears complete"))
        self.assertEqual(ReadGoalGrant(s).run(Mock()).kind,"blocked")

    def test_changed_page(self):
        s=self.fake(); s.observe=Mock(return_value=replace(VIEW,generation="two"))
        with self.assertRaises(AssistantError): ReadGoalGrant(s).run(Mock())
        s.execute.assert_not_called()
