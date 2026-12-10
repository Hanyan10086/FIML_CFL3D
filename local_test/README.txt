本地端到端测试的图（驼峰算例，用本地编译的带 beta 补丁的 cfl3d_seq）。
基线只冷启动算了 400 步（没有收敛），所以这两张图只用来说明流程和输出的样子，
不代表收敛基线上的结论。
  hump_test_one_sample.png  tools/test_one_sample.py，NCYC = 40
  hump_restart_steps.png    tools/test_restart_steps.py，NCYC = 20, 40, 80, 160
