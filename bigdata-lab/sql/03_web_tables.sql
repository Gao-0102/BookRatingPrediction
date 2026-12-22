-- ============================================================
-- 03_web_tables.sql  阶段8 前后端支撑表
-- 设计原则：模型无关（method 列标注结果来源，换模型只需重跑导出脚本）
--   t_user_profile     用户画像聚合（SQL 直接聚合，无需建模）
--   t_recommendation   个性化推荐结果（离线导出，API 只查表不跑模型）
-- ============================================================

CREATE TABLE IF NOT EXISTS t_user_profile (
    user_id     BIGINT       NOT NULL,
    n_ratings   INT          NOT NULL DEFAULT 0 COMMENT '评分数量',
    avg_rating  DECIMAL(4,2) NULL COMMENT '平均评分',
    location    VARCHAR(200) NULL COMMENT '用户位置（代表值）',
    method      VARCHAR(30)  NOT NULL DEFAULT 'sql_agg' COMMENT '画像生成方式',
    updated_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户画像（阶段8）';

CREATE TABLE IF NOT EXISTS t_recommendation (
    user_id       BIGINT       NOT NULL COMMENT '用户ID',
    method        VARCHAR(30)  NOT NULL COMMENT '推荐来源：popularity/ncf/twotower…',
    rank_no       SMALLINT     NOT NULL COMMENT '排名 1..N',
    isbn          VARCHAR(20)  NOT NULL COMMENT '书目ISBN',
    score         DECIMAL(8,4) NULL COMMENT '推荐分（口径随 method 定义）',
    reason        VARCHAR(200) NULL COMMENT '推荐理由（可选，展示用）',
    generated_at  TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, method, rank_no),
    KEY idx_rec_user_method (user_id, method)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='个性化推荐结果（离线导出，模型无关）';

-- 用户画像预填：与 bx_ratings_clean 全量聚合
INSERT INTO t_user_profile (user_id, n_ratings, avg_rating, location, method)
SELECT r.user_id,
       COUNT(*) AS n,
       ROUND(AVG(r.rating), 2) AS avg_r,
        MAX(u.location) AS loc,
       'sql_agg'
FROM bx_ratings_clean r
LEFT JOIN bx_users_clean u ON u.user_id = r.user_id
GROUP BY r.user_id
ON DUPLICATE KEY UPDATE
    n_ratings  = VALUES(n_ratings),
    avg_rating = VALUES(avg_rating),
    location   = VALUES(location),
    method     = 'sql_agg',
    updated_at = CURRENT_TIMESTAMP;
