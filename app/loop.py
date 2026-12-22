def run_agent(system, task, specs, functions, ask, max_steps=8):
    messages = [{"role": "user", "content": task}]
    for _ in range(max_steps):
        reply = ask(system, messages, specs)
        messages.append({"role": "assistant", "content": reply.content})
        if reply.stop_reason == "end_turn":
            return "done"
        if reply.stop_reason != "tool_use":
            return "failed"
        results = []
        for block in reply.content:
            if block.type != "tool_use":
                continue
            try:
                output, is_error = functions[block.name](**block.input), False
            except Exception as e:
                output, is_error = str(e), True
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": output, "is_error": is_error})
        messages.append({"role": "user", "content": results})
    return "step_limit"
