-- =====================================================================
-- P4-2 · 平台新表创建脚本（04_platform_tables.sql）
-- 依据：P4-0 p4_database_design.md §3 / p4_model_registry_design.md §3
--       / p4_recommendation_data_design.md §2
-- 约束：
--   1. 仅 CREATE TABLE IF NOT EXISTS，可重复执行；
--   2. 不含 DROP / ALTER / TRUNCATE / DELETE，不引用、不修改任何旧表；
--   3. 外键仅存在于新表之间（t_rec_item→t_rec_batch、t_rec_reason→t_rec_item、
--      t_event_outbox→t_behavior_event、t_model_registry_event→t_model_registry、
--      t_model_deployment→t_model_registry），旧表零改动；
--   4. 统一 InnoDB / utf8mb4 / utf8mb4_0900_ai_ci / DATETIME(6)（应用层 UTC）；
--   5. 与 P4-0 设计的字段偏差（均为保留 P4-1 真实登记信息，见 P4-2 验收报告）：
--      - t_model_registry 的 training_data_version / feature_version /
--        id_mapping_version / metrics_path 由 VARCHAR 改为 JSON（P4-1 登记为
--        结构化对象/数组，改 VARCHAR 会截断丢失哈希与路径）；
--      - t_model_registry 新增 extra_json JSON 列，完整保留 P4-1 注册表
--        （aliases、全部产物路径与哈希映射、映射哈希、blocking_reasons、
--        known_limitations、source_evidence、offline/online_usable 等）；
--      - 新增表间物理外键（P4-0 原设计为应用层校验；任务书验收要求
--        “主外键有效”，且新表间外键不触碰旧表）。
-- 数据库：practicum（MySQL 8.4）
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. t_model_registry：模型实验版本登记（(model_id, version) 联合主键）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_model_registry` (
  `model_id`            VARCHAR(64)  NOT NULL COMMENT '逻辑模型稳定标识，如 rec.lightgcn',
  `version`             VARCHAR(32)  NOT NULL COMMENT '实验版本，如 v1.0.0-stage5',
  `model_name`          VARCHAR(128) NOT NULL COMMENT '人类可读名称',
  `model_family`        VARCHAR(64)  NULL COMMENT '模型家族',
  `algorithm`           VARCHAR(64)  NOT NULL COMMENT '算法族',
  `stage`               VARCHAR(32)  NOT NULL COMMENT '来源阶段',
  `task_type`           VARCHAR(32)  NOT NULL COMMENT '任务类型',
  `artifact_type`       VARCHAR(32)  NOT NULL COMMENT '产物类型 model_checkpoint/encoder/data_product/baseline/strategy',
  `artifact_status`     VARCHAR(16)  NOT NULL COMMENT '产物完整性 complete/incomplete/missing/hash_mismatch',
  `checkpoint_path`     VARCHAR(512) NULL COMMENT '主产物路径（相对仓库根）',
  `checkpoint_sha256`   CHAR(64)     NULL COMMENT '主产物 SHA256（完整清单在 manifest 与 extra_json）',
  `config_path`         VARCHAR(512) NULL COMMENT '配置路径（或配置内嵌说明）',
  `config_sha256`       CHAR(64)     NULL COMMENT '配置 SHA256（可空：配置内嵌 checkpoint/报告）',
  `metrics_path_json`   JSON         NULL COMMENT '评估指标文件路径列表',
  `training_data_version_json` JSON NULL COMMENT '训练/拟合数据版本（路径+SHA256 结构化）',
  `feature_version_json` JSON       NULL COMMENT '特征/预处理版本（scaler 缺失显式记 MISSING）',
  `id_mapping_version_json` JSON    NULL COMMENT 'ID 映射版本（各映射路径+SHA256）',
  `dependency_versions_json` JSON   NULL COMMENT '依赖版本快照（python/torch/numpy/transformers 等）',
  `device_requirement`  VARCHAR(64)  NOT NULL COMMENT '设备要求 cpu/cpu_or_cuda/cuda_6gb/none_static_import',
  `input_schema`        VARCHAR(64)  NULL COMMENT '输入契约版本',
  `output_schema`       VARCHAR(64)  NULL COMMENT '输出契约版本',
  `eval_protocol`       VARCHAR(128) NULL COMMENT '指标对应评估协议，防跨协议横比',
  `training_status`     VARCHAR(32)  NOT NULL COMMENT '训练状态（P4-1 事实）',
  `evaluation_status`   VARCHAR(32)  NOT NULL COMMENT '评估状态（P4-1 事实）',
  `inference_status`    VARCHAR(32)  NOT NULL COMMENT '推理状态（P4-1 事实）',
  `offline_usable`      TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '是否具备离线推理/生成条件（P4-1 事实）',
  `online_usable`       TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '是否可在线推理（当前全部 0）',
  `model_status`        VARCHAR(16)  NOT NULL COMMENT '生命周期状态',
  `artifact_sha256`     CHAR(64)     NULL COMMENT '主产物快速校验哈希',
  `artifact_size_bytes` BIGINT       NULL COMMENT '主产物大小（字节）',
  `artifact_manifest_path` VARCHAR(512) NULL COMMENT 'P4-1 不可变 manifest 路径',
  `code_path`           VARCHAR(256) NULL COMMENT '训练/导出代码路径',
  `owner`               VARCHAR(64)  NULL COMMENT '维护人',
  `notes`               TEXT         NULL COMMENT '已知限制与说明',
  `extra_json`          JSON         NULL COMMENT 'P4-1 注册表完整补充信息（不丢失任何登记字段）',
  `created_at`          DATETIME(6)  NOT NULL COMMENT '登记时间（UTC）',
  `updated_at`          DATETIME(6)  NOT NULL COMMENT '最后更新时间（UTC）',
  PRIMARY KEY (`model_id`, `version`),
  CONSTRAINT `chk_tmr_model_status` CHECK (`model_status` IN
    ('experimental','registered','validated','deployed','deprecated','unavailable','archived')),
  CONSTRAINT `chk_tmr_artifact_status` CHECK (`artifact_status` IN
    ('complete','incomplete','missing','hash_mismatch')),
  CONSTRAINT `chk_tmr_artifact_type` CHECK (`artifact_type` IN
    ('model_checkpoint','encoder','data_product','baseline','strategy')),
  -- 实施期修正（P4-2）：原设计要求 validated ⇒ checkpoint_sha256 非空，但 rec.popularity
  -- 为 baseline（无 checkpoint，主产物哈希在 artifact_sha256），故放宽为“主产物哈希非空”
  CONSTRAINT `chk_tmr_validated_complete` CHECK (
    `model_status` NOT IN ('validated','deployed')
    OR (`artifact_status` = 'complete'
        AND (`checkpoint_sha256` IS NOT NULL OR `artifact_sha256` IS NOT NULL)))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 模型实验版本登记表（P4-2 建表，数据来自 P4-1 注册表）';

-- ---------------------------------------------------------------------
-- 2. t_model_registry_event：登记/状态变更审计（只追加）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_model_registry_event` (
  `event_id`       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `model_id`       VARCHAR(64)  NOT NULL,
  `version`        VARCHAR(32)  NOT NULL,
  `event_type`     VARCHAR(32)  NOT NULL COMMENT 'register/status_change/validate/deploy/rollback/hash_fail',
  `from_status`    VARCHAR(16)  NULL,
  `to_status`      VARCHAR(16)  NULL,
  `evidence`       VARCHAR(512) NULL COMMENT '证据/原因',
  `event_detail_json` JSON      NULL,
  `created_by`     VARCHAR(64)  NULL,
  `created_at`     DATETIME(6)  NOT NULL,
  PRIMARY KEY (`event_id`),
  KEY `idx_mre_model` (`model_id`, `version`, `created_at`),
  KEY `idx_mre_type` (`event_type`, `created_at`),
  CONSTRAINT `fk_mre_registry` FOREIGN KEY (`model_id`, `version`)
    REFERENCES `t_model_registry` (`model_id`, `version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 模型登记审计事件表（只追加）';

-- ---------------------------------------------------------------------
-- 3. t_model_deployment：部署版本与业务槽位（同 scope 仅一个 active 由应用层/事务保证）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_model_deployment` (
  `deployment_id`      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `deployment_version` VARCHAR(32)  NOT NULL COMMENT '形如 rel-2026.12.29-01',
  `scope`              VARCHAR(64)  NOT NULL COMMENT '业务槽位，如 recommendation.candidate_source',
  `model_id`           VARCHAR(64)  NOT NULL,
  `model_version`      VARCHAR(32)  NOT NULL,
  `status`             VARCHAR(16)  NOT NULL COMMENT 'active/previous/retired',
  `activated_at`       DATETIME(6)  NULL,
  `deactivated_at`     DATETIME(6)  NULL,
  `config_json`        JSON         NULL,
  `notes`              VARCHAR(512) NULL,
  `created_at`         DATETIME(6)  NOT NULL,
  `updated_at`         DATETIME(6)  NOT NULL,
  PRIMARY KEY (`deployment_id`),
  UNIQUE KEY `uk_dep_ver` (`deployment_version`, `scope`, `model_id`, `model_version`),
  KEY `idx_dep_scope_status` (`scope`, `status`),
  CONSTRAINT `chk_dep_status` CHECK (`status` IN ('active','previous','retired')),
  CONSTRAINT `fk_dep_registry` FOREIGN KEY (`model_id`, `model_version`)
    REFERENCES `t_model_registry` (`model_id`, `version`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 部署版本表（P4-3/P4-4 使用）';

-- ---------------------------------------------------------------------
-- 4. t_rec_batch：推荐批次头
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_rec_batch` (
  `batch_id`            CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT '批次 UUID',
  `request_id`          VARCHAR(64)  NULL COMMENT '生成请求幂等键',
  `target_scope`        VARCHAR(16)  NOT NULL COMMENT 'all/user_group/single_user 等',
  `user_id`             VARCHAR(64)  NULL COMMENT '单用户批次时的用户 ID',
  `user_id_type`        VARCHAR(32)  NOT NULL COMMENT 'bx_user / platform_user（ID 空间隔离）',
  `model_id`            VARCHAR(64)  NOT NULL,
  `model_version`       VARCHAR(32)  NOT NULL,
  `candidate_source`    VARCHAR(32)  NOT NULL COMMENT 'popularity / semantic_static / lightgcn 等',
  `recommendation_type` VARCHAR(32)  NOT NULL COMMENT 'personalized / fallback / legacy_popularity 等',
  `recommendation_status` VARCHAR(16) NOT NULL COMMENT 'pending/generating/ready/failed/superseded',
  `generated_at`        DATETIME(6)  NULL,
  `recommendation_reason` VARCHAR(256) NULL,
  `source_data_version` VARCHAR(256) NULL COMMENT '上游数据版本（train_positive SHA 等）',
  `generation_config_json` JSON     NULL,
  `model_snapshot_json` JSON         NULL,
  `item_count`          INT          NULL,
  `user_count`          INT          NULL,
  `top_k`               SMALLINT     NULL,
  `error_code`          VARCHAR(64)  NULL,
  `error_message`       VARCHAR(512) NULL,
  `supersedes_batch_id` CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NULL,
  `created_by`          VARCHAR(64)  NULL,
  `created_at`          DATETIME(6)  NOT NULL,
  `updated_at`          DATETIME(6)  NOT NULL,
  PRIMARY KEY (`batch_id`),
  UNIQUE KEY `uk_batch_request` (`request_id`),
  KEY `idx_batch_user_query` (`user_id_type`, `user_id`, `recommendation_status`, `generated_at`),
  KEY `idx_batch_model_version` (`model_id`, `model_version`, `generated_at`),
  KEY `idx_batch_status_created` (`recommendation_status`, `created_at`),
  CONSTRAINT `chk_batch_status` CHECK (`recommendation_status` IN
    ('pending','generating','ready','failed','superseded')),
  CONSTRAINT `chk_batch_scope` CHECK (`target_scope` IN
    ('all','user_group','single_user'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 推荐批次表（P4-3 写入；首批 popularity + semantic_static，预留 lightgcn）';

-- ---------------------------------------------------------------------
-- 5. t_rec_item：推荐明细（支持模型来源/版本/用户与图书类型/分数/排名/理由/批次）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_rec_item` (
  `rec_id`              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `batch_id`            CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `user_id`             VARCHAR(64)  NOT NULL,
  `user_id_type`        VARCHAR(32)  NOT NULL,
  `rank_no`             SMALLINT     NOT NULL,
  `book_id`             VARCHAR(64)  NOT NULL COMMENT '推荐主键统一 bx_book_id',
  `book_id_type`        VARCHAR(16)  NOT NULL,
  `isbn13`              VARCHAR(13)  NULL COMMENT '辅助展示，须校验映射，不得伪造',
  `score`               DECIMAL(10,6) NULL COMMENT '模型原始分数；不同模型含义不同，不跨模型比较',
  `score_type`          VARCHAR(32)  NULL COMMENT 'popularity_count / semantic_cosine / lightgcn_score 等',
  `source_model_id`     VARCHAR(64)  NOT NULL,
  `source_model_version` VARCHAR(32) NOT NULL,
  `candidate_source`    VARCHAR(32)  NOT NULL,
  `recommendation_type` VARCHAR(32)  NOT NULL,
  `is_fallback`         TINYINT(1)   NOT NULL DEFAULT 0,
  `fallback_reason`     VARCHAR(64)  NULL,
  `reason_available`    TINYINT(1)   NOT NULL DEFAULT 0,
  `source_rank`         INT          NULL COMMENT '来源文件中的原始排名（如 P2 Top-20 序号）',
  `created_at`          DATETIME(6)  NOT NULL,
  PRIMARY KEY (`rec_id`),
  UNIQUE KEY `uk_item_batch_user_rank` (`batch_id`, `user_id`, `rank_no`),
  KEY `idx_item_user_latest` (`user_id_type`, `user_id`, `batch_id`, `rank_no`),
  KEY `idx_item_source` (`source_model_id`, `source_model_version`),
  CONSTRAINT `fk_item_batch` FOREIGN KEY (`batch_id`)
    REFERENCES `t_rec_batch` (`batch_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 推荐明细表（Popularity/Semantic Static/LightGCN 通用）';

-- ---------------------------------------------------------------------
-- 6. t_rec_reason：结构化推荐理由与证据
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_rec_reason` (
  `reason_id`      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `rec_id`         BIGINT UNSIGNED NOT NULL,
  `batch_id`       CHAR(36) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `user_id`        VARCHAR(64)  NOT NULL,
  `user_id_type`   VARCHAR(32)  NOT NULL,
  `rank_no`        SMALLINT     NOT NULL,
  `reason_code`    VARCHAR(64)  NOT NULL,
  `reason_text`    VARCHAR(512) NULL,
  `reason_source`  VARCHAR(32)  NOT NULL COMMENT 'template/model/rule/legacy',
  `evidence_json`  JSON         NULL COMMENT '证据（仅存储，不建索引）',
  `created_at`     DATETIME(6)  NOT NULL,
  PRIMARY KEY (`reason_id`),
  UNIQUE KEY `uk_reason_rec_code` (`rec_id`, `reason_code`),
  KEY `idx_reason_batch_user` (`batch_id`, `user_id`, `rank_no`),
  CONSTRAINT `fk_reason_item` FOREIGN KEY (`rec_id`)
    REFERENCES `t_rec_item` (`rec_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 推荐理由表（P4-3 写入）';

-- ---------------------------------------------------------------------
-- 7. t_user_interest：用户兴趣状态快照（区分 P2 静态画像与在线行为）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_user_interest` (
  `state_id`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `user_id`             VARCHAR(64)  NOT NULL,
  `user_id_type`        VARCHAR(32)  NOT NULL,
  `interest_source`     VARCHAR(32)  NOT NULL COMMENT 'p2_offline_static/online_behavior/none',
  `semantic_profile_index` INT       NULL COMMENT 'P2 画像行索引（仅 bx_user，禁止与平台 ID 混用）',
  `profile_status`      VARCHAR(32)  NULL COMMENT 'has_semantic_profile/no_semantic_profile/no_train_positive/cold_start',
  `state_version`       INT UNSIGNED NOT NULL DEFAULT 1,
  `last_event_id`       VARCHAR(64)  NULL,
  `last_event_time`     DATETIME(6)  NULL,
  `last_recalculated_at` DATETIME(6) NULL,
  `is_dirty`            TINYINT(1)   NOT NULL DEFAULT 0,
  `top_interest_json`   JSON         NULL,
  `updated_at`          DATETIME(6)  NOT NULL,
  `created_at`          DATETIME(6)  NOT NULL,
  PRIMARY KEY (`state_id`),
  UNIQUE KEY `uk_interest_user` (`user_id_type`, `user_id`),
  KEY `idx_interest_dirty` (`is_dirty`, `updated_at`),
  KEY `idx_interest_source` (`interest_source`, `profile_status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 用户兴趣状态表（P4-3/P4-4 导入静态画像；旧 t_user_profile 不动）';

-- ---------------------------------------------------------------------
-- 8. t_behavior_event：行为事件（只追加；P4-5 启用）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_behavior_event` (
  `event_id`         VARCHAR(64)  NOT NULL,
  `user_id`          VARCHAR(64)  NOT NULL,
  `user_id_type`     VARCHAR(32)  NOT NULL,
  `session_id`       VARCHAR(64)  NULL,
  `event_type`       VARCHAR(32)  NOT NULL,
  `book_id`          VARCHAR(64)  NULL,
  `book_id_type`     VARCHAR(16)  NULL,
  `event_time`       DATETIME(6)  NOT NULL COMMENT '业务发生时间',
  `received_at`      DATETIME(6)  NOT NULL COMMENT '系统接收时间',
  `source`           VARCHAR(32)  NOT NULL COMMENT 'web/api/historical_replay/import',
  `payload_json`     JSON         NULL COMMENT '≤4KB，敏感字段过滤',
  `processed_status` VARCHAR(16)  NOT NULL DEFAULT 'received',
  `processing_note`  VARCHAR(256) NULL,
  `created_at`       DATETIME(6)  NOT NULL,
  PRIMARY KEY (`event_id`),
  KEY `idx_event_user_time` (`user_id_type`, `user_id`, `event_time`),
  KEY `idx_event_processing` (`processed_status`, `received_at`),
  KEY `idx_event_source_type` (`source`, `event_type`, `received_at`),
  CONSTRAINT `chk_event_status` CHECK (`processed_status` IN
    ('received','processing','processed','failed','skipped')),
  CONSTRAINT `chk_event_source` CHECK (`source` IN
    ('web','api','historical_replay','import'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 行为事件表（P4-5 启用，P4-2 仅建空表）';

-- ---------------------------------------------------------------------
-- 9. t_event_outbox：事件 outbox（P4-5 启用）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_event_outbox` (
  `outbox_id`     BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `event_id`      VARCHAR(64)  NOT NULL,
  `topic`         VARCHAR(128) NOT NULL,
  `payload_json`  JSON         NOT NULL,
  `status`        VARCHAR(16)  NOT NULL DEFAULT 'pending',
  `retry_count`   INT          NOT NULL DEFAULT 0,
  `next_retry_at` DATETIME(6)  NULL,
  `created_at`    DATETIME(6)  NOT NULL,
  `sent_at`       DATETIME(6)  NULL,
  PRIMARY KEY (`outbox_id`),
  UNIQUE KEY `uk_outbox_event` (`event_id`),
  KEY `idx_outbox_status_next` (`status`, `next_retry_at`),
  CONSTRAINT `chk_outbox_status` CHECK (`status` IN ('pending','sent','failed','dead')),
  CONSTRAINT `fk_outbox_event` FOREIGN KEY (`event_id`)
    REFERENCES `t_behavior_event` (`event_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 事件 outbox（P4-5 启用，P4-2 仅建空表）';

-- ---------------------------------------------------------------------
-- 10. t_platform_user：平台用户最小主数据（与 BX 用户 ID 空间严格隔离）
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `t_platform_user` (
  `platform_user_id`  VARCHAR(64)  NOT NULL,
  `username`          VARCHAR(64)  NOT NULL,
  `display_name`      VARCHAR(64)  NULL,
  `status`            VARCHAR(16)  NOT NULL DEFAULT 'active',
  `legacy_bx_user_id` VARCHAR(64)  NULL COMMENT '仅人工显式绑定，唯一；禁止自动映射',
  `created_at`        DATETIME(6)  NOT NULL,
  `updated_at`        DATETIME(6)  NOT NULL,
  PRIMARY KEY (`platform_user_id`),
  UNIQUE KEY `uk_pu_username` (`username`),
  UNIQUE KEY `uk_pu_legacy_bx` (`legacy_bx_user_id`),
  CONSTRAINT `chk_pu_status` CHECK (`status` IN ('active','disabled'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='P4 平台用户最小主数据表（认证字段 P4-5 评审；不导入 BX 用户）';
