# traced-template-fill 安装指引

当用户说“给我安装这个skill到claude code”或要求安装/升级本仓库的技能时，在仓库根直接运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File ".\install-claude-code.ps1"
```

或：

```cmd
install-claude-code.cmd
```

- 一键、幂等、离线；版本号自动读取 `traced-template-fill/SKILL.md`。
- **默认安装到当前 Windows 用户目录（全局）**，该用户的所有项目可用；只给某个项目安装时加 `-ProjectRoot <目录>`。
- 自动备份旧版本并运行 `doctor` 验收。
- 不要手动复制文件或修改安装脚本；失败时反馈原始输出。
- 可选参数：`-ProjectRoot <目录>`、`-User`（与默认相同）、`-SourceOnly`、`-RuntimeKit <zip>`。
- 详细说明见 [安装说明.md](安装说明.md)。
