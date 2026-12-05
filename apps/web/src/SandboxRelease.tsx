import { useEffect, useState, type FormEvent } from "react";
import { api } from "./core-client";

interface Release {
  id: string;
  digest: string;
  status: string;
  reason: string;
  expires_at: string;
}
const states: Record<string, string> = {
  pending: "待单独审批",
  approved: "已批准演练",
  executed: "已生成演练清单",
  rejected: "已拒绝",
};
export default function SandboxRelease({
  proposal,
  executed,
}: {
  proposal: string;
  executed: boolean;
}) {
  const path = "extensions/dolphin-data/changes/" + proposal + "/release-tickets";
  const [entries, setEntries] = useState<Release[]>([]),
    [tick, setTick] = useState(0),
    [error, setError] = useState(""),
    [working, setWorking] = useState(false),
    [note, setNote] = useState("");
  useEffect(() => {
    let active = true;
    api<Release[]>(path)
      .then((list) => {
        if (active) setEntries(list);
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [path, tick]);
  async function save(route: string, body: object) {
    setWorking(true);
    setError("");
    try {
      await api(route, body, crypto.randomUUID());
      setTick((t) => t + 1);
      setNote("");
    } catch (e) {
      setError(String(e));
    } finally {
      setWorking(false);
    }
  }
  function create(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    void save(path, {
      reason: f.get("reason"),
      expires_at: new Date(String(f.get("expires"))).toISOString(),
    });
  }
  if (!executed && !entries.length) return null;
  const current = entries[0],
    expired = current && Date.parse(current.expires_at) <= Date.now();
  return (
    <details className="log-evidence">
      <summary>
        R3 沙盒发布演练
        {current ? " · " + (states[current.status] ?? current.status) : ""}
      </summary>
      <p>本地开发库保存本次已验证标签的发布清单。演练需要 Owner 单独批准。</p>
      {current && (
        <p>
          {current.reason} · 有效至{" "}
          {new Date(current.expires_at).toLocaleString()}
        </p>
      )}
      {executed &&
      (!current ||
        current.status === "rejected" ||
        (expired && current.status !== "executed")) ? (
        <form className="module-form" onSubmit={create}>
          <label>
            演练理由
            <input name="reason" required maxLength={500} />
          </label>
          <label>
            演练票据有效至
            <input name="expires" type="datetime-local" required />
          </label>
          <button className="button" disabled={working}>
            申请发布演练
          </button>
        </form>
      ) : null}
      {executed && current?.status === "pending" && !expired ? (
        <div className="module-form">
          <label>
            Owner 审核理由
            <input value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div className="module-actions">
            {["approved", "rejected"].map((d) => (
              <button
                key={d}
                className="button"
                disabled={working || !note.trim()}
                onClick={() =>
                  save("approvals/" + current.id + "/decision", {
                    digest: current.digest,
                    decision: d,
                    reason: note,
                  })
                }
              >
                {d === "approved" ? "批准本次演练" : "拒绝演练"}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      {executed && current?.status === "approved" && !expired ? (
        <button
          className="button"
          disabled={working}
          onClick={() =>
            save("extensions/dolphin-data/release-tickets/" + current.id + "/record", {
              digest: current.digest,
            })
          }
        >
          生成本地演练清单
        </button>
      ) : null}
      {error && <p role="alert">{error}</p>}
    </details>
  );
}
