$c = Get-Content automation/workflow.py -Raw
"sequential" count: $([regex]::Matches($c, "sequential")).Count
"_stage_sequential" count: $([regex]::Matches($c, "_stage_sequential")).Count
"workers" count: $([regex]::Matches($c, "_workers")).Count
$e = Get-Content automation/engine.py -Raw
"own_browser" count: $([regex]::Matches($e, "own_browser")).Count
"gather" count: $([regex]::Matches($e, "asyncio.gather")).Count
