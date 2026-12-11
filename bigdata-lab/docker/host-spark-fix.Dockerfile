FROM bdprac-runtime:3.5.5-host2
USER root
COPY docker/spark-pom.xml /deps/spark-pom.xml
RUN cd /deps && mvn -B -ntp -f spark-pom.xml org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies -DincludeScope=runtime -DoutputDirectory=/tmp/spark-jars \
 && rm -r /opt/spark/jars && mv /tmp/spark-jars /opt/spark/jars \
 && find /opt/spark/jars -name '*.jar' -exec sha256sum {} + > /opt/lab-jars.sha256
COPY app/verify_runtime.py /opt/lab-verify-runtime.py
USER 185
