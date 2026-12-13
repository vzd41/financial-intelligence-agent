from uuid import uuid4
from fastapi import FastAPI, HTTPException
from app.schemas import SecurityInput
from app.graph import build_graph
app=FastAPI(title="Financial Intelligence Agent",version="0.1.0")
graph=build_graph()
@app.post("/research")
async def research(request:SecurityInput):
    run_id=str(uuid4())
    try:
        result=await graph.ainvoke({"request":request.model_dump(mode="json"),"errors":[]},
          config={"configurable":{"thread_id":run_id}})
        return {"run_id":run_id,"status":result.get("current_stage"),
          "markdown_report":result.get("markdown_report"),"json":result}
    except Exception as exc:
        raise HTTPException(status_code=500,detail=str(exc)) from exc
