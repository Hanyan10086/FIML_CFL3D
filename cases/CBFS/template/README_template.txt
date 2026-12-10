把下面 4 个文件放进这个目录（文件名要与 inp 的文件列表一致）：

  cbfs_L2_medium.inp      跑基线用的 inp：关键字段里有 "ifiml 1"，IREST = 1，MSEQ = 1
  cbfs_L2_medium.x        网格
  bc2008_L2_medium.data   入口边界 2008 的数据文件
  restart.bin             基线 SST-2003 收敛后的重启文件

不要放 bayes.dat。这个说明文件本身不会被用到，可以删掉。
