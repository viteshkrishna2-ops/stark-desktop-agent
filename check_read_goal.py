"""Actual headless Edge integration, offline synthetic pages, scripted model choice."""
from threading import Event
from web_session import Session, ReadGoalGrant
ROOT="https://stark.invalid/"
CHILD=ROOT+"guide/"
FIXTURES={ROOT:'<h1>Welcome</h1><a href="/guide/">Library guide</a>',
          CHILD:'<h1>Hours</h1><p>The library opens on Monday.</p>'}
class Demo(Session):
    def plan(self):
        def select(g,v,options,*_):
            return next(x for x in options if (x.kind=="discover" if v.url==ROOT
                        else x.kind=="evidence" and "Monday" in x.text))
        return super().plan(select)
def check():
    s=Demo("Find when the library opens",(ROOT,),Event(),fixtures=FIXTURES,headless=True)
    try:
        result=ReadGoalGrant(s).run(print)
        assert result.kind=="done" and "Monday" in result.label and CHILD in result.label,result
        assert len(s.history)==2 and "discover" not in result.label
        print(result.label)
        print("Isolated two-step reading goal verified.")
    finally:
        s.close()
if __name__=="__main__":
    check()
