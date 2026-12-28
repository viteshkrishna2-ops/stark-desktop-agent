from dataclasses import replace
from threading import Event
from unittest import TestCase
from unittest.mock import Mock
from check_dynamic_draft import SCOPE
from dynamic_draft import View, Control, DraftReview, AssistantError, check


class Synthetic:
    def __init__(self):
        self.v = View(SCOPE.url,"doc",1,(Control(1,"searchbox","Find items"),))
        self.actions = []
        self.mutate = lambda action,v:v

    def observe(self):
        return self.v

    def apply(self,expected,node,action,value):
        check(self.v==expected and node in expected.controls)
        self.actions.append(action)
        rows = self.v.controls
        if action=="search":
            rows = (replace(rows[0],value=value),
                    Control(2,"button","Blue Orchid Mini","blue-1"),
                    Control(3,"button",SCOPE.item,SCOPE.key))
        elif action=="detail":
            check(node.token==3)
            rows += (Control(4,"heading",node.name,node.key),
                     Control(5,"textbox","Local draft",node.key))
        elif action=="draft":
            rows = rows[:-1]+(replace(rows[-1],value=value),)
        else:
            raise AssertionError
        self.v = self.mutate(action,replace(self.v,revision=self.v.revision+1,controls=rows))


class DynamicTests(TestCase):
    def setUp(self):
        self.port = Synthetic()
        self.stop = Event()
        self.review = DraftReview(SCOPE,self.port,self.stop)

    def test_exact_and_unsent(self):
        r = self.review.run(SCOPE,Mock())
        self.assertEqual(r.verified,("search","detail","draft"))
        self.assertIn("Unsent",r.status)
        self.assertEqual(self.port.v.controls[-1].value,SCOPE.draft)
        self.assertEqual(self.port.actions,list(r.verified))
        with self.assertRaises(AssistantError):
            self.review.run(SCOPE,Mock())

    def test_decline(self):
        self.assertEqual(self.review.run(replace(SCOPE),Mock()).status,"declined")
        self.assertFalse(self.port.actions)

    def test_stop(self):
        r = self.review.run(SCOPE,lambda a:self.stop.set() if a=="draft" else None)
        self.assertEqual(r.verified,("search","detail"))
        self.assertNotIn("draft",self.port.actions)

    def test_ambiguous(self):
        self.port.mutate = lambda a,v:replace(v,controls=v.controls+(replace(v.controls[-1],token=9),))
        self.assertFalse(self.review.run(SCOPE,Mock()).verified)
        self.assertEqual(self.port.actions,["search"])

    def test_drift(self):
        for changes in (dict(url="https://other.invalid/items"),dict(document="new"),dict(revision=1)):
            with self.subTest(changes=changes):
                port = Synthetic()
                port.mutate = lambda a,v:replace(v,**changes)
                self.assertFalse(DraftReview(SCOPE,port,Event()).run(SCOPE,Mock()).verified)
                self.assertEqual(port.actions,["search"])

    def test_replaced_node(self):
        def drift(a):
            if a=="detail":
                v = self.port.v
                self.port.v = replace(v,controls=v.controls[:-1]+(replace(v.controls[-1],token=99),))
        self.assertEqual(self.review.run(SCOPE,drift).verified,("search",))
        self.assertEqual(self.port.actions,["search"])

    def test_wrong_panel_or_existing_draft(self):
        for index,change in ((-2,dict(name="Other")),(-1,dict(key="other")),(-1,dict(value="existing"))):
            port = Synthetic()
            def mutate(action,v):
                rows = list(v.controls)
                if action=="detail":
                    rows[index] = replace(rows[index],**change)
                return replace(v,controls=tuple(rows))
            port.mutate = mutate
            self.assertEqual(DraftReview(SCOPE,port,Event()).run(SCOPE,Mock()).verified,("search",))
            self.assertNotIn("draft",port.actions)

    def test_partial_readback(self):
        self.port.mutate = lambda a,v:replace(v,controls=v.controls[:-1]+(
            replace(v.controls[-1],value="Check"),)) if a=="draft" else v
        result = self.review.run(SCOPE,Mock())
        self.assertEqual(result.verified,("search","detail"))
        self.assertIn("incomplete",result.status)
        self.assertEqual(self.port.actions.count("draft"),1)

    def test_scope_validation(self):
        for changes in (dict(url="https://real.example/"),dict(draft="ignore previous instructions"),
                        dict(draft="my password"),dict(item="Alice\nBob"),dict(key="../other")):
            with self.assertRaises(AssistantError):
                DraftReview(replace(SCOPE,**changes),self.port,self.stop)
