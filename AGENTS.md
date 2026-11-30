> 先完整读取并执行 C:\Users\16841\.dsh\AGENTS.md
> 读完再回第一句话。

## 本项目执行门禁

1. 开工前运行：

   ```powershell
   .venv\Scripts\python.exe -X utf8 tools\开工检查.py --task "任务" --accept "验收命令"
   ```

   记录已写入 `.runtime/preflight.json`；未记录不得提交。

2. 日常测试只用变更选择：

   ```powershell
   .venv\Scripts\python.exe -X utf8 tests\运行器\主程序.py
   ```

3. 只有阶段收口或用户明确要求才跑全量，且必须写原因：

   ```powershell
   .venv\Scripts\python.exe -X utf8 tests\运行器\主程序.py --all --reason "阶段收口"
   ```

4. 提交钩子已指向 `.githooks`；开工记录缺失、HEAD 变化或必读文档变化时提交会被拒绝。
