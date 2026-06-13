import json
import threading
from typing import List

from cachetools import TTLCache
from dotenv import load_dotenv
from mongoengine import connect, disconnect, get_connection

from entity import Tool
from tools.openapi_importer import OpenApiImportError, parse_openapi_tools
from utils import logger, model_api_key

load_dotenv()


class ToolManager:
    def __init__(self, mongo_host, mongo_db, mongo_port, milvus_uri, milvus_db_name):
        from customize_milvus_wrapper import CustomizeMilvus
        from models.qwen_reranker_model import get_qwen_reranker_instance

        try:
            existing_connection = get_connection()
            if existing_connection:
                disconnect()
        except Exception as e:
            logger.warning(f"Checking existing MongoDB connection failed, reconnecting: {e}")

        self.mongoClient = connect(mongo_db, host=mongo_host, port=mongo_port)
        self.db_name = mongo_db
        self.cache_lock = threading.Lock()
        self.sync_lock = threading.RLock()
        self.tool_cache = TTLCache(maxsize=100, ttl=3600)
        self.milvus = CustomizeMilvus(milvus_uri, milvus_db_name)

        if model_api_key:
            self.reranker = get_qwen_reranker_instance(model_api_key)
        else:
            raise ValueError("Please set model_api_key environment variable")

        try:
            self.check_consistency(rebuild=True)
        except Exception as e:
            logger.error(f"Tool index consistency check failed on startup: {e}")

    def delete_all_tools(self):
        with self.sync_lock:
            tools = list(Tool.objects.all())
            Tool.objects.delete()
            try:
                self.milvus.drop_collection(collection_name="tools")
            except Exception as e:
                logger.error(f"Failed to drop Milvus tools collection, rebuilding from MongoDB: {e}")
                self.rebuild_milvus_index()
            self.clear_cache()
            logger.info(f"Deleted {len(tools)} tools from MongoDB and Milvus")

    def get_raw_all_tools(self):
        return Tool.objects.all()

    def get_all_tools(self):
        tools = Tool.objects.all()
        results = []
        index = 1
        for tool in tools:
            arguments = []
            for chat_parameter in tool.request_body:
                arguments.append({
                    "name": chat_parameter.name,
                    "description": chat_parameter.description,
                    "schema": {
                        "type": chat_parameter.type,
                        "format": chat_parameter.format,
                        "enum": chat_parameter.enum,
                    }
                })
            request_body = json.dumps(arguments, ensure_ascii=False)
            results.append({
                "key": tool.tool_id,
                "index": index,
                "name": tool.name_for_human,
                "description": tool.description,
                "params": request_body,
                "method": tool.method
            })
            index += 1
        return results

    def delete_tools(self, tool_ids):
        with self.sync_lock:
            tools = self.get_tools_by_ids(tool_ids)
            for tool in tools:
                Tool.objects(tool_id=tool.tool_id).delete()

            try:
                self.milvus.delete_tools(tools)
            except Exception as e:
                logger.error(f"Failed to delete tools from Milvus, rebuilding from MongoDB: {e}")
                self.rebuild_milvus_index()

            self.clear_cache()

    def get_next_tool_id(self):
        db = self.mongoClient[self.db_name]
        counter = db.counters.find_one_and_update(
            {"_id": "tool_id"},
            {"$inc": {"sequence_value": 1}},
            upsert=True,
            return_document=True
        )
        return counter["sequence_value"]

    def insert_tools(self, tools: List[Tool]):
        with self.sync_lock:
            new_tools = []
            try:
                for tool in tools:
                    tool.tool_id = self.get_next_tool_id()
                    tool.save()
                    new_tools.append(tool)

                self.milvus.insert_tools("tools", new_tools)
                self.clear_cache()
                return new_tools
            except Exception as e:
                logger.error(f"Failed to sync inserted tools to Milvus, rolling back MongoDB writes: {e}")
                for tool in new_tools:
                    try:
                        Tool.objects(tool_id=tool.tool_id).delete()
                    except Exception as rollback_error:
                        logger.error(f"Rollback failed for tool {tool.tool_id}: {rollback_error}")
                self.clear_cache()
                raise

    def clear_cache(self):
        with self.cache_lock:
            for tool_id in list(self.tool_cache.keys()):
                self.tool_cache.pop(tool_id, None)

    def rebuild_milvus_index(self):
        with self.sync_lock:
            tools = list(Tool.objects.all())
            self.milvus.drop_collection(collection_name="tools")
            if tools:
                self.milvus.insert_tools("tools", tools)
            self.clear_cache()
            return {
                "rebuilt": True,
                "mongo_tool_count": len(tools),
                "milvus_tool_count": len(tools),
            }

    def check_consistency(self, rebuild=False):
        with self.sync_lock:
            self.clear_cache()
            mongo_ids = {int(tool.tool_id) for tool in Tool.objects.all()}
            try:
                milvus_ids = set(self.milvus.get_tool_ids("tools"))
            except Exception as e:
                logger.error(f"Failed to read Milvus tool ids: {e}")
                milvus_ids = set()

            missing_in_milvus = sorted(mongo_ids - milvus_ids)
            stale_in_milvus = sorted(milvus_ids - mongo_ids)
            consistent = not missing_in_milvus and not stale_in_milvus
            report = {
                "consistent": consistent,
                "mongo_tool_count": len(mongo_ids),
                "milvus_tool_count": len(milvus_ids),
                "missing_in_milvus": missing_in_milvus,
                "stale_in_milvus": stale_in_milvus,
                "rebuilt": False,
            }

            if rebuild and not consistent:
                logger.warning(f"Tool index mismatch detected, rebuilding Milvus index: {report}")
                rebuild_report = self.rebuild_milvus_index()
                report.update(rebuild_report)
                report["missing_in_milvus"] = []
                report["stale_in_milvus"] = []
                report["consistent"] = True

            return report

    def get_tools_by_ids_from_mongo(self, tool_ids: List[int]):
        tools = []
        for tool_id in tool_ids:
            try:
                tools.append(Tool.objects.get(tool_id=tool_id))
            except Exception:
                logger.warning(f"Tool [{tool_id}] does not exist")
        return tools

    def get_tools_by_ids(self, tool_ids: List[int]) -> List[Tool]:
        if len(tool_ids) == 0:
            return []

        with self.cache_lock:
            cached_tools = [self.tool_cache.get(pid) for pid in tool_ids]

        missing_tool_ids = [
            tool_id for tool_id, tool in zip(tool_ids, cached_tools) if tool is None
        ]
        cached_tools = [tool for tool in cached_tools if tool is not None]

        if missing_tool_ids:
            data = self.get_tools_by_ids_from_mongo(missing_tool_ids)
            for tool in data:
                with self.cache_lock:
                    self.tool_cache[tool.tool_id] = tool
                cached_tools.append(tool)

        return cached_tools

    def get_tools_by_operationIds(self, operationIds) -> List[Tool]:
        tools = []
        for operationId in operationIds:
            try:
                tools.append(Tool.objects.get(operationId=operationId))
            except Exception:
                logger.info(f"Tool with operationId {operationId} does not exist.")
        return tools

    def upload_file(self, filename):
        try:
            with open(filename, 'r', encoding='utf-8') as file:
                data = json.load(file)
        except json.JSONDecodeError as exc:
            raise OpenApiImportError(
                "OPENAPI_INVALID_JSON",
                "Uploaded OpenAPI file is not valid JSON.",
                {"filename": filename, "line": exc.lineno, "column": exc.colno},
            ) from exc
        return self.insert_tools(parse_openapi_tools(data))

    def test_milvus(self, ids):
        return self.milvus.get_all_entity(ids)

    def search_tools_with_rerank(self, query, top_k=20, final_top_n=5):
        candidate_tool_ids = self.milvus.get_docs("tools", query, topk=top_k)
        candidate_tools = self.get_tools_by_ids(candidate_tool_ids)
        candidates_for_rerank = [
            f"{tool.name_for_human}: {tool.description}" for tool in candidate_tools
        ]
        reranked_indices = self.reranker.rerank(query, candidates_for_rerank)
        final_tools = [candidate_tools[i] for i in reranked_indices]
        return final_tools[:final_top_n]


if __name__ == "__main__":
    toolManager = ToolManager('localhost', "tools", 27017, "http://127.0.0.1:19530", "tool_db")
    toolManager.delete_all_tools()
    toolManager.upload_file("../api_data/dataset_apis_aliyun.json")
    for tool in Tool.objects.all():
        logger.info(f"tool_id: {tool.tool_id}, tool_name: {tool.name_for_human}")
