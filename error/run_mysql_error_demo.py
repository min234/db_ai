# run_mysql_error_demo.py
from error_to_jsonl import ErrorToJsonlConfig, JsonlErrorCatcher

class FakeMySQLError(Exception):
    """MySQL 드라이버가 흔히 주는 형태 (errno, message) 흉내"""
    pass

def main():
    cfg = ErrorToJsonlConfig(
        app="ai_code",
        env="test",
        version="0.1.0",
        git_sha="local",
        jsonl_path="./errors.jsonl",
    )
    catcher = JsonlErrorCatcher(cfg)

    # 1) 1062 Duplicate entry
    try:
        raise FakeMySQLError(1062, "Duplicate entry 'test@test.com' for key 'users.email'")
    except Exception as e:
        catcher.catch(
            e,
            where={"module": "user_repo.py", "fn": "create_user"},
            context={"op": "INSERT", "table": "users"},  # ✅ 해결책 말고 메타만
        )

    # 2) 1213 Deadlock
    try:
        raise FakeMySQLError(1213, "Deadlock found when trying to get lock; try restarting transaction")
    except Exception as e:
        catcher.catch(
            e,
            where={"module": "order_repo.py", "fn": "create_order"},
            context={"op": "UPDATE", "table": "orders"},
        )

    # 3) 그냥 코드 에러도 들어오는지
    try:
        1 / 0
    except Exception as e:
        catcher.catch(
            e,
            where={"module": "demo", "fn": "main"},
            context={"note": "non-mysql error also captured"},
        )

    print("DONE. Check ./errors.jsonl (each line = one ErrorEvent JSON)")

if __name__ == "__main__":
    main()
