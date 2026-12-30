-- 仅在空卷首次建库时执行，应用不使用管理员账号
\getenv password APP_PASSWORD
CREATE ROLE thesis_app LOGIN PASSWORD :'password';
ALTER DATABASE thesis_assistant OWNER TO thesis_app;
