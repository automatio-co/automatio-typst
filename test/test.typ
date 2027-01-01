#import "/lib.typ": automatio
#let (ask, ask-table, ask-rows) = automatio(json("automatio.json"), source: true)
#set page(width: 16cm, height: auto, margin: 1cm)
= Title: #ask("SHAKY title", source: false)
First: #ask("Where is \"coffee\" in Köln? 50% \\ off #1 $x$")

Again: #ask("Where is \"coffee\" in Köln? 50% \\ off #1 $x$", source: (sources, day) => [ (#sources.len() sources, #day)])

Failing: #ask("ENDS badly"). Nothing: #ask("NOTHING there").

#figure(ask-table(("River", "Length in km", "Rank"), "Rivers", stroke: none), caption: [Rivers])
#ask-table(("a", "b"), "NUMBERS", missing: [none], source: false)
#ask-rows(("River", "Length in km", "Rank"), "Rivers", rows => {
  let largest = calc.max(..rows.map(r => r.at(1)))
  stack(spacing: 3pt, ..rows.map(r => box(fill: blue.lighten(50%), width: 1cm + 9cm * calc.max(r.at(1), 0) / largest, inset: 3pt, [#r.at(0) #r.at(1)])))
}, source: false)
#context [Questions: #query(<automatio-question>).len()]
