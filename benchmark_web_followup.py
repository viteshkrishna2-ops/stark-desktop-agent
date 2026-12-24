from benchmark_web import ROOT,run
from benchmark_web_done import cases,pages
if __name__=="__main__":
    run(cases,pages,True)
    extra={
        ROOT+"recipes":'<h1>Recipe notebook</h1><details><summary>Ingredients</summary>Oats</details><details><summary>Method</summary>Mix</details>',
        ROOT+"timetable":'<h1>Train routes</h1><input type=search autocomplete=off aria-label="City">',
        ROOT+"glossary":"<h1>Glossary</h1>"+"<p>Definition</p>"*120,
        ROOT+"events":"<h1>Events</h1><p>Concert</p>",
    }
    new=[
        ("recipe",["recipes"],"Please expand Ingredients.",lambda v:v.items[0][3]=="open" and v.items[1][3]=="closed"),
        ("city",["timetable"],'Set City to "Pune"',lambda v:v.items[0][3]=="Pune"),
        ("definitions",["glossary"],"Scroll down a single time",lambda v:v.y==500),
        ("concert",["events","recipes"],"Open recipes and then come back to events",lambda v:len(v.pages)==2 and v.tab==0)]
    run(new,extra,True)
