# Teleop 部署接口补丁

`piperx.patch` 适用于 [Teleop_Data_Collection 的对应版本](https://github.com/ZhangCXLVII/Teleop_Data_Collection/tree/5701177907381ca65f7ce7e48dcab7856a723334)，保留上游 Apache 2.0 许可。补丁修改了两个 Python 文件，支持指定 PiPER X 型号、选择是否下发夹爪命令、传入参数列表及接入双视角记录器。

在本仓库根目录对相邻的原版检出运行以下命令。已应用补丁的设备无需重复执行。

```bash
git -C ../Teleop_Data_Collection apply --check "$PWD/integrations/teleop/piperx.patch"
git -C ../Teleop_Data_Collection apply "$PWD/integrations/teleop/piperx.patch"
```

将 `configs/boxes.env.example` 和 `configs/pi05.env.example` 分别复制到 `configs/.env.boxes` 和 `configs/.env.pi05`，按现场设备和远程推理环境填写。配置采用每行一项的字面量，避免变量展开。SSH 凭据由本机管理。真实设备和模型还需匹配项目的控制及校验配置。
