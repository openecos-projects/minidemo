# ECOS I2C 原版来源

RTL 与 AT24C04 模型逐字复制自 ECOS_SoC2609/new_ip/i2c；通用寄存器和 APB 宏
来自 ECOS_SoC2609/new_ip/common。来源逐文件映射见 provenance.json，
从项目根目录执行 `sha256sum -c ip/i2c/vendor/SHA256SUMS` 检查。

原文件保留许可与版权声明。性能优化仅发生在相邻 rtl 目录；原版使用
__VERILOG__ 扁平端口配置，SV_ASSRT_DISABLE 关闭依赖原环境的辅助 X 检查器。
AT24 模型原配置为 AT24C04A、5 V 时序；它用于功能对照，不代表板级 3.3 V 器件签核。
