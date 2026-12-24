from benchmark_web import ROOT,run

pages={
 ROOT+"museum":"<h1>Museum</h1><details><summary>Early years</summary>Founded 1910</details><details><summary>Visiting</summary>Closed Tuesdays</details>",
 ROOT+"map":"<h1>Map</h1><p>West wing</p>",
 ROOT+"catalog":'<h1>Catalog</h1><input type=search autocomplete=off aria-label="Title">',
 ROOT+"trail":"<h1>Trail guide</h1>"+"<p>Signpost</p>"*75,
}
cases=[
 ("museum",["museum"],"Show me the Visiting details.",lambda v:v.items[1][3]=="open" and v.items[0][3]=="closed"),
 ("catalog",["catalog"],'Put "Dune" into the title search box.',lambda v:v.items[0][3]=="Dune"),
 ("trail",["trail"],"Move down once to see more of the trail.",lambda v:v.y==500),
 ("switch",["museum","map"],"Go to the map, then return to the museum.",lambda v:len(v.pages)==2 and v.tab==0)
]
if __name__=="__main__":
    run(cases,pages,True)
