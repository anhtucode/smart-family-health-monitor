function New-PrivateRuntimeDirectory([string]$Path) {
    $taskWorkspace=[IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot)).TrimEnd('\')
    $taskTarget=[IO.Path]::GetFullPath($Path).TrimEnd('\')
    if(-not $taskTarget.StartsWith($taskWorkspace+'\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Private runtime directory must stay within this project.' }
    $taskUser=[Security.Principal.WindowsIdentity]::GetCurrent().User
    if(Test-Path -LiteralPath $taskTarget) {
        $taskAcl=Get-Acl -LiteralPath $taskTarget
        $taskOwner=$taskAcl.GetOwner([Security.Principal.SecurityIdentifier]).Value
        $taskRules=@($taskAcl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]))
        $taskExpected=@($taskUser.Value,'S-1-5-18')
        if(-not $taskAcl.AreAccessRulesProtected -or $taskOwner -ne $taskUser.Value -or $taskRules.Count -ne 2) { throw 'Existing runtime directory has unexpected permissions; refusing to place secrets there.' }
        foreach($taskRule in $taskRules) {
            if($taskRule.IdentityReference.Value -notin $taskExpected -or $taskRule.AccessControlType -ne 'Allow' -or $taskRule.FileSystemRights -ne 'FullControl') { throw 'Unexpected runtime access rule.' }
        }
        if(@($taskRules | ForEach-Object { $_.IdentityReference.Value } | Sort-Object -Unique).Count -ne 2) { throw 'Private runtime requires both the current user and SYSTEM access rules.' }
        return
    }
    $null=New-Item -ItemType Directory -Path $taskTarget
    $taskAcl=New-Object Security.AccessControl.DirectorySecurity
    $taskAcl.SetAccessRuleProtection($true,$false);$taskAcl.SetOwner($taskUser)
    foreach($taskIdentity in @($taskUser,(New-Object Security.Principal.SecurityIdentifier('S-1-5-18')))) {
        $taskRule=New-Object Security.AccessControl.FileSystemAccessRule($taskIdentity,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
        $taskAcl.AddAccessRule($taskRule)
    }
    Set-Acl -LiteralPath $taskTarget -AclObject $taskAcl
}
