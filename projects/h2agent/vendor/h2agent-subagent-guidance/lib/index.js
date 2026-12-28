/**
 * H2agent host plugin: add the subagent delegation routing guidance as a
 * host-scoped system prompt section so agent presets do not shadow it.
 */
export const name = "h2agent-subagent-guidance";
export const inject = ["systemPrompt"];

export function apply(ctx, config) {
    const text = typeof config?.text === "string" ? config.text.trim() : "";
    if (!text) return;
    ctx.systemPrompt.section({
        name: "h2agent:subagent-routing",
        order: 6500,
        text,
    });
}
