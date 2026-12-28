def run_agent(system, task, specs, tools, ask, max_steps=8):
    messages = []
    messages.append({"role": "user", "content": task})
    for i in range(max_steps):
        reply = ask(system, messages, specs)
        if reply.stop_reason == "incomplete":
            continue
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
                function = tools[block.name]
                output, is_error = function(**block.input), False
            except Exception as e:
                output, is_error = str(e), True
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": output, "is_error": is_error})
        messages.append({"role": "user", "content": results})
    return "step_limit"
