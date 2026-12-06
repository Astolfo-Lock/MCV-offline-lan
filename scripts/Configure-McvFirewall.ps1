[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Root,[string]$AlsoRoot,
      [Parameter(Mandatory=$true)][string]$BackendPython,[switch]$Audit)
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=New-Object Text.UTF8Encoding($false)
$mcvRoots=@($Root)
if($AlsoRoot){$mcvRoots+= $AlsoRoot}
$mcvBackend=(Resolve-Path -LiteralPath $BackendPython).Path
if([IO.Path]::GetFileName($mcvBackend) -ine 'python.exe'){throw 'Expected the launcher Python executable.'}
$mcvPlans=@()
foreach($mcvInputRoot in $mcvRoots){
    $mcvRoot=(Resolve-Path -LiteralPath $mcvInputRoot).Path.TrimEnd('\')
    if(!(Test-Path -LiteralPath (Join-Path $mcvRoot 'src\launcher_gui.py'))){throw 'Expected an MCV project/package.'}
    $mcvHash=[Security.Cryptography.SHA256]::Create()
    try{$mcvId=([BitConverter]::ToString($mcvHash.ComputeHash([Text.Encoding]::UTF8.GetBytes($mcvRoot.ToLowerInvariant())))).Replace('-','').Substring(0,16)}finally{$mcvHash.Dispose()}
    $mcvStandalone=(Test-Path -LiteralPath (Join-Path $mcvRoot 'portable.json')) -or (Test-Path -LiteralPath (Join-Path $mcvRoot 'research\current-hdd-candidate.json'))
    $mcvRelative=if($mcvStandalone){@('research\runtime\native\standalone-host\client\ModernCombatVersus.exe','research\runtime\native\standalone-client\client\ModernCombatVersus.exe')}else{@('host\ModernCombatVersus.exe','network-client\ModernCombatVersus.exe','network-client-two\ModernCombatVersus.exe','research\runtime\native\steam-join\client\ModernCombatVersus.exe')}
    $mcvGroup='MCVS LAN '+$mcvId
    $mcvRules=@()
    $mcvIndex=0
    foreach($mcvRelativePath in $mcvRelative){
        $mcvProgram=[IO.Path]::GetFullPath((Join-Path $mcvRoot $mcvRelativePath))
        if(!$mcvProgram.StartsWith($mcvRoot+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Native path escaped installation.'}
        foreach($mcvProtocol in @('TCP','UDP')){
            $mcvRules += [ordered]@{name=('MCVS-'+$mcvId+'-'+$mcvIndex+'-'+$mcvProtocol);program=$mcvProgram;protocol=$mcvProtocol;local_port='Any'}
        }
        $mcvIndex++
    }
    $mcvRules += [ordered]@{name=('MCVS-'+$mcvId+'-backend-TCP');program=$mcvBackend;protocol='TCP';local_port='18080'}
    $mcvPlans += [ordered]@{root=$mcvRoot;group=$mcvGroup;backend_python=$mcvBackend;profiles=@('Private','Public');remote_address='LocalSubnet';rules=$mcvRules}
}
if($Audit){[ordered]@{audit=$true;plans=$mcvPlans;changes_applied=$false}|ConvertTo-Json -Depth 8;exit 0}
if(!([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)){throw 'Administrator authorization is required once to install the scoped MCV firewall rules.'}
foreach($mcvPlan in $mcvPlans){
    $mcvDisabled=@()
    $mcvApps=@($mcvPlan.rules|ForEach-Object {$_.program}|Sort-Object -Unique)
    # Explicit blocks override allow rules. Only clear local inbound blocks for
    # these exact programs; preserve all other apps, profiles and old probe rules.
    $mcvOldBlocks=@(Get-NetFirewallRule -PolicyStore PersistentStore -Direction Inbound -Action Block -ErrorAction SilentlyContinue | Where-Object {$_.Enabled -eq 'True'})
    foreach($mcvBlock in $mcvOldBlocks){
        $mcvFilter=$mcvBlock|Get-NetFirewallApplicationFilter
        if($mcvApps -icontains $mcvFilter.Program){
            $mcvDisabled += [ordered]@{name=$mcvBlock.Name;display_name=$mcvBlock.DisplayName;was_enabled=$true}
        }
    }
    $mcvBackup=Join-Path $mcvPlan.root ('research\backups\firewall-v10-'+[Guid]::NewGuid().ToString('N')+'.json')
    New-Item -ItemType Directory -Path (Split-Path $mcvBackup -Parent) -Force|Out-Null
    [ordered]@{plan=$mcvPlan;previous_enabled_blocks=$mcvDisabled}|ConvertTo-Json -Depth 8|Set-Content -LiteralPath $mcvBackup -Encoding UTF8
    foreach($mcvRule in $mcvPlan.rules){
        $mcvExisting=Get-NetFirewallRule -PolicyStore PersistentStore -Name $mcvRule.name -ErrorAction SilentlyContinue
        if($mcvExisting -and $mcvExisting.Group -cne $mcvPlan.group){throw 'An unrelated rule uses the reserved MCV name; preserved.'}
        $mcvParameters=@{PolicyStore='PersistentStore';Name=$mcvRule.name;DisplayName=$mcvRule.name;Group=$mcvPlan.group;Direction='Inbound';Action='Allow';Enabled='True';Profile=@('Private','Public');Program=$mcvRule.program;Protocol=$mcvRule.protocol;LocalPort=$mcvRule.local_port;RemoteAddress='LocalSubnet';EdgeTraversalPolicy='Block';Description='MCV launcher: exact executable, local subnet only. No global firewall changes.'}
        if($mcvExisting){
            $mcvSet=@{}
            foreach($mcvKey in $mcvParameters.Keys){if($mcvKey -notin @('DisplayName','Group')){$mcvSet[$mcvKey]=$mcvParameters[$mcvKey]}}
            Set-NetFirewallRule @mcvSet|Out-Null
        }else{New-NetFirewallRule @mcvParameters|Out-Null}
    }
    foreach($mcvBlock in $mcvDisabled){Disable-NetFirewallRule -PolicyStore PersistentStore -Name $mcvBlock.name|Out-Null}
    foreach($mcvRule in $mcvPlan.rules){
        $mcvRead=Get-NetFirewallRule -PolicyStore PersistentStore -Name $mcvRule.name
        $mcvApp=$mcvRead|Get-NetFirewallApplicationFilter
        $mcvAddress=$mcvRead|Get-NetFirewallAddressFilter
        if($mcvRead.Enabled -ne 'True' -or $mcvRead.Action -ne 'Allow' -or $mcvApp.Program -ine $mcvRule.program -or 'LocalSubnet' -notin $mcvAddress.RemoteAddress){throw 'MCV firewall rule readback failed.'}
    }
    $mcvReport=Join-Path $mcvPlan.root 'research\runtime\firewall-config.json'
    New-Item -ItemType Directory -Path (Split-Path $mcvReport -Parent) -Force|Out-Null
    [ordered]@{format=1;status='configured';root=$mcvPlan.root;backend_python=$mcvBackend;group=$mcvPlan.group;rule_names=@($mcvPlan.rules|ForEach-Object {$_.name});remote_address='LocalSubnet';profiles=@('Private','Public');disabled_previous_blocks=$mcvDisabled;backup=$mcvBackup;verified=$true}|ConvertTo-Json -Depth 6|Set-Content -LiteralPath $mcvReport -Encoding UTF8
}
[ordered]@{status='configured';roots=@($mcvPlans|ForEach-Object {$_.root});scope='LocalSubnet';global_firewall_settings_changed=$false}|ConvertTo-Json -Compress
