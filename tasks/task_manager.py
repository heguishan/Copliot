import threading
import traceback
import uuid

from mongoengine import connect

from entity import Task
from utils import logger
from utils.error_contract import build_task_error


class TaskManager:
    def __init__(self, mongo_host, mongo_db, mongo_port):
        self.mongoClient = connect(mongo_db, host=mongo_host, port=mongo_port)
        self.cache_lock = threading.Lock()

    def create_task(self):
        while True:
            task_id = str(uuid.uuid4())
            task = Task.objects(task_id=task_id).first()
            if task is None:
                break

        task = Task()
        task.task_id = task_id
        task.status = 0
        task.edges = []
        task.nodes = []
        task.error = {}
        task.systemOutput = "初始化任务"
        task.save()
        return task_id

    def update_task(self, task_id, nodes, edges, systemOutput, isSuccess, isEnd, error=None):
        try:
            task = Task.objects.get(task_id=task_id)
            if not task:
                logger.warning(f"任务[{task_id}]不存在")
                return None

            if task.status == -1:
                logger.warning(f"Task[{task_id}] is already terminal; update ignored.")
                return None

            logger.info(
                f"Updating task {task_id}: nodes={nodes}, edges={edges}, "
                f"systemOutput={systemOutput}, isSuccess={isSuccess}, isEnd={isEnd}"
            )
            if isEnd:
                task.isSuccess = isSuccess
                task.status = -1
            else:
                task.status = task.status + 1
                task.isSuccess = "任务实时执行调用情况"

            task.nodes = nodes
            task.edges = edges
            task.systemOutput = systemOutput
            task.error = error if isinstance(error, dict) else {}
            task.save()
            return task_id
        except Exception as e:
            logger.error(f"任务[{task_id}]保存失败: {e}\n{traceback.format_exc()}")
        return None

    def mark_task_timeout(self, task_id, timeout_seconds):
        task_error = build_task_error(
            code="TASK_TIMEOUT",
            message="Task execution timed out.",
            details={"task_id": task_id, "timeout_seconds": timeout_seconds},
        )
        return self.update_task(
            task_id,
            [],
            [],
            task_error["message"],
            "任务处理超时",
            True,
            error=task_error,
        )

    def clear_incomplete_tasks(self):
        cleared_task_ids = []
        try:
            for task in Task.objects(status__ne=-1):
                task.status = -1
                task.nodes = []
                task.edges = []
                task.isSuccess = "任务已清除"
                task.systemOutput = "未完成任务已清除，不再继续轮询或执行。"
                task.error = build_task_error(
                    code="TASK_CLEARED",
                    message="Incomplete task was cleared.",
                    details={"task_id": task.task_id},
                )
                task.save()
                cleared_task_ids.append(task.task_id)
            return {
                "cleared": len(cleared_task_ids),
                "task_ids": cleared_task_ids,
                "message": "已清除未完成任务。",
            }
        except Exception as e:
            logger.error(f"清除未完成任务失败: {e}\n{traceback.format_exc()}")
            return {
                "cleared": 0,
                "task_ids": [],
                "message": "清除未完成任务失败。",
            }

    def get_task_by_id(self, task_id):
        try:
            task = Task.objects.get(task_id=task_id)
            if not task:
                logger.warning(f"任务[{task_id}]不存在")
                return None
            return task
        except Exception as e:
            logger.error(f"获取任务[{task_id}]失败: {e}\n{traceback.format_exc()}")
            return None


if __name__ == "__main__":
    taskManager = TaskManager("localhost", "tools", 27017)
    task_id = taskManager.create_task()
    logger.info(task_id)
