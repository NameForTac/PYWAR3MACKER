#ifndef MyAppVersion
#define MyAppVersion "1.9.0"
#endif
#ifndef SourceDir
#define SourceDir "..\release_app\War3PyStudio_Portable"
#endif
#ifndef OutputDir
#define OutputDir "..\release_app"
#endif
#define AppExe "PY作图小助手.exe"

[Setup]
AppId={{9F4C7B2A-3E81-4D5A-9A14-7B2C18E05F17}}
AppName=PY作图小助手 (War3Py Studio)
AppVersion={#MyAppVersion}
DefaultDirName={autopf}\War3PyStudio
DefaultGroupName=War3Py Studio
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UsePreviousPrivileges=yes
CloseApplications=yes
AppMutex=War3PyStudio_SingleInstance_Mutex
Compression=lzma2/ultra64
SolidCompression=yes
#if VER >= 0x06030000
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#else
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
#endif
SetupIconFile=..\app.ico
UninstallDisplayIcon={app}\PY作图小助手.exe
OutputDir={#OutputDir}
OutputBaseFilename=War3PyStudio_v{#MyAppVersion}_Setup
ChangesAssociations=yes
WizardStyle=modern

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Default.isl"

[Messages]
SetupAppTitle=安装程序
SetupWindowTitle=安装 %1
UninstallAppTitle=卸载程序
UninstallAppFullTitle=卸载 %1
InformationTitle=提示
ConfirmTitle=确认
ErrorTitle=错误
ButtonBack=< 上一步(&B)
ButtonNext=下一步(&N) >
ButtonInstall=安装(&I)
ButtonOK=确定
ButtonCancel=取消
ButtonYes=是(&Y)
ButtonNo=否(&N)
ButtonFinish=完成(&F)
ButtonBrowse=浏览(&B)...
ButtonNewFolder=新建文件夹(&M)
ButtonWizardBrowse=浏览(&R)...
PrivilegesRequiredOverrideTitle=选择安装范围
PrivilegesRequiredOverrideInstruction=希望为哪些用户安装 %1？
PrivilegesRequiredOverrideText1=为所有用户安装需要管理员权限。
PrivilegesRequiredOverrideText2=可以仅为当前用户安装，也可以为所有用户安装。
PrivilegesRequiredOverrideAllUsers=为所有用户安装(&A)
PrivilegesRequiredOverrideAllUsersRecommended=为所有用户安装(&A)（推荐）
PrivilegesRequiredOverrideCurrentUser=仅为当前用户安装(&M)
PrivilegesRequiredOverrideCurrentUserRecommended=仅为当前用户安装(&M)（推荐）
WelcomeLabel1=欢迎使用 [name] 安装向导
WelcomeLabel2=即将在您的电脑上安装 [name/ver]。%n%n请先保存工作并关闭正在运行的程序。
ClickNext=单击“下一步”继续，或单击“取消”退出安装。
WizardSelectDir=选择安装位置
SelectDirDesc=您希望将 [name] 安装到哪里？
SelectDirLabel3=程序将安装到以下文件夹。
SelectDirBrowseLabel=单击“下一步”继续，或单击“浏览”选择其他文件夹。
DiskSpaceGBLabel=至少需要 [gb] GB 可用磁盘空间。
DiskSpaceMBLabel=至少需要 [mb] MB 可用磁盘空间。
BrowseDialogTitle=选择文件夹
BrowseDialogLabel=请选择一个文件夹，然后单击“确定”。
DirExistsTitle=文件夹已存在
DirExists=文件夹 %n%n%1%n%n已存在。是否继续安装？
DirDoesntExistTitle=文件夹不存在
DirDoesntExist=文件夹 %n%n%1%n%n不存在。是否创建？
WizardSelectTasks=选择附加任务
SelectTasksDesc=安装时需要执行哪些附加任务？
SelectTasksLabel2=选择安装 [name] 时需要执行的附加任务，然后单击“下一步”。
WizardReady=准备安装
ReadyLabel1=现在可以开始安装 [name]。
ReadyLabel2a=单击“安装”继续，或单击“上一步”检查安装选项。
ReadyLabel2b=单击“安装”开始安装。
ReadyMemoDir=安装位置
ReadyMemoTasks=附加任务
WizardPreparing=正在准备安装
PreparingDesc=正在准备将 [name] 安装到您的电脑。
ApplicationsFound=以下程序正在使用需要更新的文件。建议允许安装程序自动关闭这些程序。
ApplicationsFound2=以下程序正在使用需要更新的文件。建议允许安装程序自动关闭这些程序。安装完成后将尝试重新启动它们。
CloseApplications=自动关闭程序(&A)
DontCloseApplications=不要关闭程序(&D)
WizardInstalling=正在安装
InstallingLabel=正在安装 [name]，请稍候。
StatusClosingApplications=正在关闭程序...
StatusRestartingApplications=正在重新启动程序...
StatusExtractFiles=正在解压文件...
StatusCreateIcons=正在创建快捷方式...
StatusCreateDirs=正在创建目录...
StatusCreateIniEntries=正在写入配置...
StatusCreateRegistryEntries=正在写入注册表...
StatusFinishingInstallation=正在完成安装...
FinishedHeadingLabel=[name] 安装完成
FinishedLabelNoIcons=已成功安装 [name]。
FinishedLabel=已成功安装 [name]。您可以通过快捷方式启动程序。
ClickFinish=单击“完成”退出安装向导。
FinishedRestartLabel=需要重启电脑才能完成 [name] 的安装。现在重启吗？
FinishedRestartMessage=需要重启电脑才能完成 %1 的安装。现在重启吗？
YesRadio=是，立即重启(&Y)
NoRadio=否，稍后重启(&N)
ExitSetupTitle=退出安装
ExitSetupMessage=安装尚未完成。确定要退出吗？
SetupAppRunningError=请先关闭 %1，再继续安装。
UninstallAppRunningError=请先关闭 %1，再继续卸载。
ConfirmUninstall=确定要卸载 %1 及其所有组件吗？
UninstallStatusLabel=正在从电脑中移除 %1，请稍候。
UninstalledAll=%1 已成功卸载。
UninstalledMost=%1 已卸载。部分文件需要手动删除。
UninstalledAndNeedsRestart=需要重启电脑才能完成 %1 的卸载。现在重启吗？

[CustomMessages]
Desktop=创建桌面快捷方式
FileAssoc=在资源管理器右键菜单中添加打开地图和项目的选项
Launch=运行 PY作图小助手
Cleanup=是否同时删除本机的用户配置、升级缓存和用户版 SDK？%n%n选择“否”可保留这些数据。
MarkerError=无法写入安装标记，请检查安装目录权限。

[Tasks]
Name: "desktopicon"; Description: "{cm:Desktop}"
Name: "fileassoc"; Description: "{cm:FileAssoc}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Excludes: "saver\*,saver"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
Name: "{app}\saver"; Flags: uninsneveruninstall

[Icons]
Name: "{group}\PY作图小助手"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\PY作图小助手"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.w3x\shell\War3PyStudio"; ValueType: string; ValueName: ""; ValueData: "用 PY作图小助手 打开地图"; Tasks: fileassoc; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.w3x\shell\War3PyStudio"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\PY作图小助手.exe,0"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.w3x\shell\War3PyStudio\command"; ValueType: string; ValueName: ""; ValueData: """{app}\PY作图小助手.exe"" ""%1"""; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.toml\shell\War3PyStudio"; ValueType: string; ValueName: ""; ValueData: "用 PY作图小助手 打开项目"; Tasks: fileassoc; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.toml\shell\War3PyStudio"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\PY作图小助手.exe,0"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\SystemFileAssociations\.toml\shell\War3PyStudio\command"; ValueType: string; ValueName: ""; ValueData: """{app}\PY作图小助手.exe"" ""%1"""; Tasks: fileassoc

[Run]
Filename: "{app}\PY作图小助手.exe"; Description: "{cm:Launch}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: files; Name: "{app}\.installed"

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    if not SaveStringToFile(ExpandConstant('{app}\.installed'), 'War3PyStudio', False) then
      RaiseException(CustomMessage('MarkerError'));
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  if (CurUninstallStep = usPostUninstall) and (not UninstallSilent) then
    if MsgBox(CustomMessage('Cleanup'), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    begin
      Data := ExpandConstant('{localappdata}\War3PyStudio\');
      DelTree(ExpandConstant('{app}\saver'), True, True, True);
      DelTree(Data + 'saver', True, True, True);
      DelTree(Data + 'runtime_sdk', True, True, True);
      DelTree(Data + 'update_cache', True, True, True);
      DelTree(Data + '_update_staging', True, True, True);
    end;
end;
