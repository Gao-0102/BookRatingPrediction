# api 镜像：基于现有 runtime 镜像，补装 FastAPI 服务依赖
# 基于项目现有 runtime 镜像（内含 Spark/Hadoop 客户端/Python 环境）
FROM bdprac-runtime:3.5.5-host3

# 国内镜像源安装 API 依赖（纯 Python 包，体积小）
# 基础镜像默认用户为 spark（无 /home 写权限），需切换 root 装入系统 site-packages
USER root
RUN pip install --no-cache-dir \
        -i https://pypi.tuna.tsinghua.edu.cn/simple \
        fastapi uvicorn pymysql

WORKDIR /lab
