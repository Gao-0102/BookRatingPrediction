# P4-6 worker 镜像：基于现有 runtime 镜像，补装 numpy（动态推荐向量计算）
# 基础镜像已含 pymysql（workspace 验证过）；运行时网络 internal，依赖必须在构建期装好
FROM bdprac-runtime:3.5.5-host3

USER root
RUN pip install --no-cache-dir \
        -i https://pypi.tuna.tsinghua.edu.cn/simple \
        numpy

WORKDIR /wd
# Worker 脚本与向量资产经 compose 卷只读挂载，不 COPY 进镜像
