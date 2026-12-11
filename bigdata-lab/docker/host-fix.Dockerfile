FROM bdprac-runtime:3.5.5-host1
USER root
COPY docker/hdfs-pom.xml /deps/hdfs-pom.xml
RUN cd /deps && mvn -B -ntp -f hdfs-pom.xml org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies -DincludeScope=runtime -DoutputDirectory=/tmp/hdfs-jars \
 && rm -r /opt/hadoop/jars && mv /tmp/hdfs-jars /opt/hadoop/jars
USER 185
