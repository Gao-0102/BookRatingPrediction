FROM maven:3.9.9-eclipse-temurin-17 AS connectors
WORKDIR /deps
COPY docker/pom.xml .
RUN mvn -B -ntp org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies -DincludeScope=runtime -DincludeArtifactIds=spark-sql-kafka-0-10_2.12,spark-token-provider-kafka-0-10_2.12,kafka-clients,commons-pool2 -DoutputDirectory=/jars

FROM spark:3.5.5-scala2.12-java17-python3-ubuntu
USER root
COPY requirements.txt /tmp/lab-requirements.txt
RUN python3 -m pip install --no-cache-dir --target /opt/lab-python -r /tmp/lab-requirements.txt \
 && python3 -m pip freeze --path /opt/lab-python > /opt/lab-python-freeze.txt
COPY --from=connectors /jars/ /opt/spark/jars/
COPY app/verify_runtime.py /opt/lab-verify-runtime.py
ENV PYTHONPATH=/opt/lab-python PYTHONIOENCODING=utf-8
# Named checkpoint volume belongs to spark UID 185. No host paths are chowned.
RUN mkdir -p /checkpoints && chown 185:0 /checkpoints \
 && find /opt/spark/jars -name '*.jar' -exec sha256sum {} + > /opt/lab-jars.sha256
USER 185
WORKDIR /lab
ENTRYPOINT []
CMD ["sleep", "infinity"]
