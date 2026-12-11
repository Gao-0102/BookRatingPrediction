@echo off
rem Connect to the lab MySQL (Docker) - practicum database
mysql -h127.0.0.1 -P13316 -ustudent -plab_student_only_2026 --get-server-public-key practicum
