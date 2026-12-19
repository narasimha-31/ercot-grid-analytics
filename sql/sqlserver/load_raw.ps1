# shortcut: drops and reloads everything each run, switch to incremental when daily refresh starts
$ErrorActionPreference = 'Stop'
sqlcmd -S localhost -E -C -b -d ercot -i sql/sqlserver/create_raw.sql
if ($LASTEXITCODE) { throw 'create_raw.sql failed' }
foreach ($t in 'zone_demand', 'grid_hourly', 'fuel_gen', 'weather') {
    bcp "ercot.raw.$t" in "data/raw/$t.csv" -S localhost -T -u -c -t ',' -F 2
    if ($LASTEXITCODE) { throw "bcp $t failed" }
}
