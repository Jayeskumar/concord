# Store your Meko API key in the user-level MEKO_API_KEY environment variable (Windows).
# Run it yourself in PowerShell:  powershell -ExecutionPolicy Bypass -File scripts\set-meko-key.ps1
# The key is read without echo and never written to any file in this repository.
# Open a new terminal afterwards so Claude Code and Codex see the variable.

$secure = Read-Host -Prompt "Paste your Meko API key (Settings > API Keys; starts with mko_tkn_)" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try {
    $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
} finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}
if (-not $key.StartsWith("mko_tkn_")) {
    Write-Error "That does not look like a Meko key (expected the mko_tkn_ prefix). Nothing was saved."
    exit 1
}
[Environment]::SetEnvironmentVariable("MEKO_API_KEY", $key, "User")
Write-Output "Saved MEKO_API_KEY for your Windows user. Open a new terminal before starting Claude Code or Codex."
