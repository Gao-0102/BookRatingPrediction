#!/bin/sh
set -eu
command="$1"; shift
case "$command" in
  namenode) main=org.apache.hadoop.hdfs.server.namenode.NameNode ;;
  datanode) main=org.apache.hadoop.hdfs.server.datanode.DataNode ;;
  dfs) main=org.apache.hadoop.fs.FsShell ;;
  dfsadmin) main=org.apache.hadoop.hdfs.tools.DFSAdmin ;;
  version) main=org.apache.hadoop.util.VersionInfo ;;
  *) echo "Minimal teaching launcher supports namenode, datanode, dfs, dfsadmin, version" >&2; exit 2 ;;
esac
exec /opt/java/bin/java -Xmx"${HADOOP_HEAPSIZE_MAX:-512}"m -Dlog4j.configuration=file:/opt/hadoop/log4j.properties -Dhadoop.home.dir=/opt/hadoop -Dhadoop.log.dir=/tmp -cp "${HADOOP_CONF_DIR:-/opt/hadoop}:/opt/hadoop:/opt/hadoop/jars/*" "$main" "$@"
