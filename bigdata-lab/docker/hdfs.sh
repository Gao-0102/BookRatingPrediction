#!/bin/bash
set -euo pipefail
export HADOOP_HOME=/opt/hadoop
export PATH="$HADOOP_HOME/bin:$PATH"
case "$1" in
  namenode)
    mkdir -p /data/name
    if [ ! -f /data/name/current/VERSION ]; then
      # Never format an existing directory containing unknown content.
      if [ -n "$(ls -A /data/name)" ]; then
        echo 'Refusing to format a nonempty NameNode directory' >&2
        exit 1
      fi
      hdfs namenode -format -nonInteractive -clusterid bdprac-20261206
    fi
    exec hdfs namenode
    ;;
  datanode)
    mkdir -p /data/data
    exec hdfs datanode
    ;;
  *) exit 2 ;;
esac
