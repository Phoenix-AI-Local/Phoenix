from typing import Any, Dict, List


def generate_plan_dag(*, goal: str, tasks: List[Dict[str, Any]]) -> Dict[str, Any]:
    mermaid_lines = ["graph TD", f'  Goal["🎯 Goal: {goal}"]']
    nodes = []
    edges = []
    
    for idx, task in enumerate(tasks, 1):
        tid = task.get("task_id") or f"task_{idx}"
        title = task.get("title") or task.get("goal") or f"Task {idx}"
        status = task.get("status") or "queued"
        
        node_id = f"T{idx}"
        node_label = f"{title} [{status}]"
        
        nodes.append({"id": node_id, "task_id": tid, "label": title, "status": status})
        
        # Link Goal to first level tasks
        if idx == 1:
            mermaid_lines.append(f'  Goal --> {node_id}["{node_label}"]')
        else:
            prev_node = f"T{idx-1}"
            mermaid_lines.append(f'  {prev_node} --> {node_id}["{node_label}"]')
            edges.append({"from": prev_node, "to": node_id})
    
    mermaid_chart = "\n".join(mermaid_lines)
    return {
        "ok": True,
        "goal": goal,
        "mermaid": mermaid_chart,
        "nodes": nodes,
        "edges": edges,
        "task_count": len(tasks),
    }
