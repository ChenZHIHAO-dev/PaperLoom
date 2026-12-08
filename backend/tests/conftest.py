"""测试应用只读取隔离快照，不在测试生命周期启动外网同步。"""
import os

os.environ["DEADLINES_AUTO_REFRESH"] = "false"
