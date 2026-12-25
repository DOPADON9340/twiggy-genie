import { useEffect, useState } from "react";
import { Users, Copy, RefreshCw, Plus, Minus } from "lucide-react";
import { api } from "./api";
import "./GroupMeal.css";

function readInvite() {
  return /^#meal=([A-Za-z0-9_-]{43})$/.exec(window.location.hash)?.[1] || "";
}

export default function GroupMeal({ token, disabled, beginTransfer, endTransfer, onTransfer, Modal }) {
  const [invite, setInvite] = useState(readInvite);
  const [open, setOpen] = useState(() => Boolean(readInvite()));
  const [draft, setDraft] = useState(null);
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");
  const [problem, setProblem] = useState("");
  const [info, setInfo] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    function followLink() {
      const key = readInvite();
      setDraft(null);
      setInvite(key);
      setOpen(Boolean(key));
      setProblem("");
      setQuery("");
    }
    window.addEventListener("hashchange", followLink);
    return () => window.removeEventListener("hashchange", followLink);
  }, []);

  useEffect(() => {
    if (!open || !invite || busy) return;
    let live = true;
    let timer;
    async function read() {
      try {
        const result = await api("/api/groups/draft", {
          token, method: "POST", body: { invite, query },
        });
        if (live) {
          setDraft(result);
          setProblem("");
          timer = setTimeout(read, 8000);
        }
      } catch (error) {
        if (live) {
          setDraft(null);
          setProblem(error.message);
        }
      }
    }
    timer = setTimeout(read, 250);
    return () => { live = false; clearTimeout(timer); };
  }, [open, invite, query, busy, refresh, token]);

  function changeLink(key) {
    window.history.replaceState(null, "", window.location.pathname +
      window.location.search + (key ? "#meal=" + key : ""));
    setInvite(key);
    setDraft(null);
    setQuery("");
    setInfo("");
    setProblem("");
  }

  async function act(action, dishId) {
    if (busy) return;
    if (action === "transfer" && (disabled || !beginTransfer())) return;
    setBusy(true);
    setInfo("");
    try {
      if (action === "create") {
        const result = await api("/api/groups", { token, method: "POST", body: {} });
        changeLink(result.invite);
        return;
      }
      const result = await api("/api/groups/draft", {
        token, method: "POST",
        body: { action, invite, version: draft.version, dish_id: dishId, query },
      });
      if (result.cart || result.closed) {
        changeLink("");
        setOpen(false);
        if (result.cart) onTransfer(result.cart);
      } else {
        setDraft(result);
        setInfo(action === "add" ? "Added to the shared meal." : "Removed one portion.");
      }
    } catch (error) {
      setInfo(error.message || "Please refresh and try again.");
    } finally {
      if (action === "transfer") endTransfer();
      setBusy(false);
    }
  }
  const link = window.location.origin + window.location.pathname + "#meal=" + invite;
  const locked = busy;
  return <>
    <button className="meal-launch" onClick={() => setOpen(true)}>
      <Users size={16}/> Group order
    </button>
    {open && <Modal title="Group order" onClose={() => { if (!busy) setOpen(false); }}>
      <div className="meal">
        {!invite ? <>
          <p>Choose a restaurant together. Friends can add their dishes for two hours. Only the host can move the meal to checkout.</p>
          <button disabled={locked} className="meal-primary" onClick={() => act("create")}>Start a shared meal</button>
        </> : <>
          <div className="meal-row">
            <button onClick={async () => {
              try {
                await navigator.clipboard.writeText(link);
                setInfo("Invite copied. Share it with friends in your city.");
              } catch { setInfo("Select the link below to copy it manually."); }
            }}><Copy size={15}/> Copy invite</button>
            <button disabled={locked} onClick={() => setRefresh(n => n+1)}><RefreshCw size={14}/> Refresh</button>
          </div>
          <input aria-label="Private group link" readOnly value={link} onFocus={e => e.target.select()}/>
          <small>Anyone signed in with this link in the same city can contribute. Share privately.</small>
          {problem && <p role="alert">{problem}</p>}
          {!draft && !problem && <p>Opening shared meal…</p>}
          {draft && <>
            <div className="meal-summary">
              <strong>{draft.city} · {draft.owner ? "Hosting" : "Guest"} · ₹{draft.total} subtotal</strong>
              <small>Closes {new Date(draft.expires).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"})}</small>
              {!draft.items.length && <p>The first dish sets the restaurant.</p>}
              {draft.items.map((item,i) => <div className="meal-row" key={i}>
                <span>{item.quantity} × {item.name} {item.mine && "(you)"}<small>Listed allergens: {item.allergens.join(", ") || "none"}</small></span>
                <b>₹{item.amount}</b>
                {item.mine && <button aria-label={"Remove one "+item.name} disabled={locked}
                  onClick={() => act("remove",item.id)}><Minus size={15}/></button>}
              </div>)}
            </div>
            {draft.owner && <>
              <button className="meal-primary" disabled={locked || disabled || !draft.items.length}
                onClick={() => act("transfer")}>Lock meal &amp; move to my cart</button>
              <small>{disabled && "Wait for the current request to finish. "}Requires an empty personal cart. Review and confirm separately in your cart.</small>
            </>}
            <input type="search" aria-label="Search group menu" placeholder="Search restaurants or dishes"
              maxLength={80} value={query} onChange={e => setQuery(e.target.value)}/>
            {!draft.menu.length && <p>No matches. Try a different search.</p>}
            <div className="meal-options">
              {draft.menu.map(d => <div className="meal-row" key={d.id}>
                <span><b>{d.name} · ₹{d.price}</b><small>{d.restaurant} · {d.diet}</small>
                  <small>Listed allergens: {d.allergens.join(", ") || "none"}</small></span>
                <button disabled={locked} aria-label={"Add "+d.name} onClick={() => act("add", d.id)}>
                  <Plus size={16}/> Add
                </button>
              </div>)}
            </div>
          </>}
          {draft?.owner && <button disabled={locked} onClick={() => {
            if (window.confirm("Close this invite and discard the shared draft?")) act("close");
          }}>Discard shared meal</button>}
          {(!draft || !draft.owner) && <button disabled={locked} onClick={() => changeLink("")}>Forget link on this device</button>}
        </>}
        {info && <p role="status">{info}</p>}
      </div>
    </Modal>}
  </>;
}
