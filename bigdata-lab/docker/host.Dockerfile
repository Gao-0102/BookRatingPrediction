FROM bdprac-python-base:3.10-5be5aaecb962 AS archive-base
USER root
COPY vendor/jre.tar.gz vendor/hadoop-source.tar.gz vendor/maven.tar.gz /archives/
RUN mkdir -p /opt/java /opt/hadoop/bin /opt/maven /tmp/hadoop-source \
 && tar xzf /archives/jre.tar.gz -C /opt/java --strip-components=1 \
 && tar xzf /archives/hadoop-source.tar.gz -C /tmp/hadoop-source --strip-components=1 \
 && tar xzf /archives/maven.tar.gz -C /opt/maven --strip-components=1 \
 && cp -r /tmp/hadoop-source/hadoop-common-project/hadoop-common/src/main/webapps /opt/hadoop/webapps \
 && cp -r /tmp/hadoop-source/hadoop-hdfs-project/hadoop-hdfs/src/main/webapps/. /opt/hadoop/webapps/ \
 && for app in hdfs datanode secondary journal nfs3; do mkdir -p /opt/hadoop/webapps/$app/WEB-INF; cp /opt/hadoop/webapps/proto-web.xml /opt/hadoop/webapps/$app/WEB-INF/web.xml; done \
 && rm -r /tmp/hadoop-source \
 && rm -r /archives
ENV JAVA_HOME=/opt/java HADOOP_HOME=/opt/hadoop SPARK_HOME=/opt/spark
ENV PATH=/opt/java/bin:/opt/hadoop/bin:/opt/spark/bin:/opt/maven/bin:$PATH
COPY docker/pom.xml /deps/pom.xml
COPY docker/hdfs-pom.xml /deps/hdfs-pom.xml
RUN cd /deps && mvn -B -ntp -f hdfs-pom.xml org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies -DincludeScope=runtime -DoutputDirectory=/opt/hadoop/jars
COPY docker/hdfs-cli.sh /opt/hadoop/bin/hdfs
COPY docker/hdfs-log4j.properties /opt/hadoop/log4j.properties
RUN chmod 755 /opt/hadoop/bin/hdfs
COPY vendor/spark-source.tar.gz /tmp/spark-source.tar.gz
RUN mkdir -p /opt/spark && tar xzf /tmp/spark-source.tar.gz -C /opt/spark --strip-components=1 && rm /tmp/spark-source.tar.gz
COPY docker/spark-pom.xml /deps/spark-pom.xml
RUN cd /deps && mvn -B -ntp -f spark-pom.xml org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies -DincludeScope=runtime -DoutputDirectory=/opt/spark/jars
RUN pip install --no-cache-dir --index-url https://pypi.org/simple py4j==0.10.9.7
COPY requirements.txt /deps/requirements.txt
COPY requirements-minimal.txt /deps/requirements-minimal.txt
ARG INSTALL_OPTIONAL=0
RUN pip install --no-cache-dir --index-url https://pypi.org/simple -r /deps/requirements-minimal.txt \
 && if [ "$INSTALL_OPTIONAL" = 1 ]; then pip install --no-cache-dir --index-url https://pypi.org/simple -r /deps/requirements.txt; fi \
 && pip freeze > /opt/lab-python-freeze.txt
COPY app/verify_runtime.py /opt/lab-verify-runtime.py
RUN groupadd --gid 185 spark && useradd --uid 185 --gid 185 --no-create-home spark \
 && mkdir /checkpoints && chown 185:185 /checkpoints \
 && find /opt/spark/jars -name '*.jar' -exec sha256sum {} + > /opt/lab-jars.sha256
ENV PYTHONIOENCODING=utf-8 PYSPARK_PYTHON=python3 PYTHONPATH=/opt/spark/python
USER 185
WORKDIR /lab
ENTRYPOINT []
CMD ["sleep", "infinity"]
