import {
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import ReactMarkdown from "react-markdown";

import {
  ArrowUp,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock,
  Flame,
  Leaf,
  LogOut,
  MapPin,
  MessageCircle,
  Mic,
  Minus,
  Package,
  Plus,
  Settings,
  ShoppingBag,
  Sparkles,
  Truck,
  Utensils,
  Volume2,
  X,
} from "lucide-react";

import {
  api,
  login,
  signup,
  demoLogin,
  getProfile,
  updateProfile,
  streamEvents,
} from "./api";

import "./App.css";
import "./BackgroundChat.css";
import GroupMeal from "./GroupMeal";


const CITIES = [
  "Bengaluru",
  "Mumbai",
  "Delhi",
  "Hyderabad",
  "Pune",
  "Chennai",
];

const DIETS = [
  ["veg", "Vegetarian"],
  ["nonveg", "Non-vegetarian"],
  ["jain", "Jain"],
  ["eggetarian", "Eggetarian"],
];

const ALLERGENS = [
  ["peanut", "Peanuts"],
  ["tree_nut", "Tree nuts"],
  ["dairy", "Dairy"],
  ["gluten", "Gluten"],
  ["soy", "Soy"],
  ["egg", "Egg"],
  ["shellfish", "Shellfish"],
];

const DEFAULT_PROFILE = {
  city: "Bengaluru",
  address: "",
  diet: "veg",
  allergens: [],
  budget: 500,
};

const STAGES = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];


const money = (value) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(Number(value || 0));


const readable = (value = "") =>
  value
    .replaceAll("_", " ")
    .toLowerCase()
    .replace(/^./, (letter) =>
      letter.toUpperCase()
    );


function profilePayload(profile) {
  return {
    city: profile.city,
    address: profile.address.trim(),
    diet: profile.diet,
    allergens: profile.allergens || [],
    budget: Number(profile.budget),
  };
}


// ==================================================
// BRAND COMPONENT
// ==================================================

function Brand() {
  return (
    <div className="brand">
      <div className="brand-mark">
        <Utensils size={21} />
      </div>

      <div>
        <strong>
          twiggy<span>.</span>
        </strong>

        <small>genie</small>
      </div>
    </div>
  );
}


// ==================================================
// PROFILE FORM
// ==================================================

function ProfileFields({ value, onChange }) {
  function update(key, next) {
    onChange({
      ...value,
      [key]: next,
    });
  }

  function toggleAllergen(allergen) {
    const selected = value.allergens || [];

    update(
      "allergens",
      selected.includes(allergen)
        ? selected.filter(
            (item) => item !== allergen
          )
        : [...selected, allergen]
    );
  }

  return (
    <div className="profile-fields">
      <label>
        Delivery city

        <select
          value={value.city}
          onChange={(event) =>
            update("city", event.target.value)
          }
        >
          {CITIES.map((city) => (
            <option key={city}>
              {city}
            </option>
          ))}
        </select>
      </label>

      <label>
        Delivery address

        <textarea
          required
          value={value.address}
          placeholder="House number, street and locality"
          onChange={(event) =>
            update("address", event.target.value)
          }
        />
      </label>

      <label>
        Dietary preference

        <select
          value={value.diet}
          onChange={(event) =>
            update("diet", event.target.value)
          }
        >
          {DIETS.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </label>

      <label>
        Default order budget (₹)

        <input
          type="number"
          min="1"
          max="1000000"
          required
          value={value.budget}
          onChange={(event) =>
            update("budget", event.target.value)
          }
        />
      </label>

      <div>
        <label>Allergens to avoid</label>

        <div className="allergen-options">
          {ALLERGENS.map(([id, label]) => (
            <button
              type="button"
              key={id}
              aria-pressed={
                (value.allergens || []).includes(id)
              }
              className={
                (value.allergens || []).includes(id)
                  ? "chip selected"
                  : "chip"
              }
              onClick={() => toggleAllergen(id)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}


// ==================================================
// AUTHENTICATION PAGE
// ==================================================

function AuthPage({ onLogin }) {
  const [mode, setMode] = useState("login");

  const [form, setForm] = useState({
    name: "",
    email: "",
    password: "",
  });

  const [profile, setProfile] = useState({
    ...DEFAULT_PROFILE,
  });

  const [busy, setBusy] = useState(false);

  const [error, setError] = useState("");


  async function submit(event) {
    event.preventDefault();

    setBusy(true);
    setError("");

    try {
      const token =
        mode === "signup"
          ? await signup(
              form,
              profilePayload(profile)
            )
          : await login(
              form.email,
              form.password
            );

      onLogin(token);
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }


  async function tryDemo() {
    setBusy(true);
    setError("");

    try {
      onLogin(await demoLogin());
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
    }
  }


  function field(key, value) {
    setForm((previous) => ({
      ...previous,
      [key]: value,
    }));
  }


  return (
    <main className="auth-layout">

      <section className="auth-hero">

        <Brand />

        <div className="auth-hero-content">

          <div className="hero-icon">
            <Sparkles size={58} />
          </div>

          <h1>
            Good food starts with a conversation.
          </h1>

          <p>
            Tell Genie what you crave. Your budget,
            dietary preferences and delivery time
            come first.
          </p>

          <div className="sample-chat">
            Something spicy under ₹300,
            no peanuts, please.
          </div>

          <div className="sample-response">
            <CheckCircle2 size={20} />

            Let's find something that fits.
          </div>

        </div>
      </section>

      <section className="auth-panel">

        <div className="auth-form">

          <h2>
            {mode === "login"
              ? "Welcome back"
              : "Create your Twiggy account"}
          </h2>

          <p>
            {mode === "login"
              ? "Sign in to continue to Genie."
              : "Set your food and delivery preferences."}
          </p>

          <form onSubmit={submit}>

            {mode === "signup" && (
              <label>
                Name

                <input
                  required
                  value={form.name}
                  autoComplete="name"
                  onChange={(event) =>
                    field(
                      "name",
                      event.target.value
                    )
                  }
                />
              </label>
            )}

            <label>
              Email

              <input
                type="email"
                autoComplete="email"
                required
                value={form.email}
                onChange={(event) =>
                  field(
                    "email",
                    event.target.value
                  )
                }
              />
            </label>

            <label>
              Password

              <input
                type="password"
                required
                minLength={8}
                autoComplete={
                  mode === "signup"
                    ? "new-password"
                    : "current-password"
                }
                value={form.password}
                onChange={(event) =>
                  field(
                    "password",
                    event.target.value
                  )
                }
              />
            </label>

            {mode === "signup" && (
              <ProfileFields
                value={profile}
                onChange={setProfile}
              />
            )}

            {error && (
              <div className="error-banner">
                {error}
              </div>
            )}

            <button
              className="primary-button full"
              disabled={busy}
            >
              {busy
                ? "Please wait..."
                : mode === "login"
                  ? "Sign in"
                  : "Create account"}
            </button>

          </form>

          <button
            type="button"
            className="text-button"
            disabled={busy}
            onClick={() => {
              setError("");

              setMode(
                mode === "login"
                  ? "signup"
                  : "login"
              );
            }}
          >
            {mode === "login"
              ? "New to Twiggy? Create an account"
              : "Already registered? Sign in"}
          </button>

          <button
            className="secondary-button full"
            disabled={busy}
            onClick={tryDemo}
          >
            Try with a demo profile
          </button>

        </div>
      </section>

    </main>
  );
}


// ==================================================
// MODAL COMPONENT
// ==================================================

function Modal({
  title,
  children,
  onClose,
}) {
  useEffect(() => {

    function handleKey(event) {
      if (event.key === "Escape") {
        onClose();
      }
    }

    window.addEventListener(
      "keydown",
      handleKey
    );

    return () =>
      window.removeEventListener(
        "keydown",
        handleKey
      );

  }, [onClose]);


  return (
    <div
      className="modal-backdrop"
      onClick={onClose}
    >

      <section
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
        onClick={(event) =>
          event.stopPropagation()
        }
      >

        <div className="modal-heading">

          <h2>{title}</h2>

          <button
            className="icon-button"
            aria-label="Close"
            onClick={onClose}
          >
            <X size={21} />
          </button>

        </div>

        {children}

      </section>

    </div>
  );
}


// ==================================================
// LIVE ORDER TRACKER
// ==================================================

function OrderTracker({
  order,
  onCancel,
}) {
  if (!order) return null;

  const currentIndex = STAGES.indexOf(
    order.status
  );

  return (
    <section className="tracking-card">

      <div className="tracking-header">

        <div className="tracking-icon">
          <Truck size={25} />
        </div>

        <div>
          <h3>
            {readable(order.status)}
          </h3>

          <small>
            Order #{order.order_id?.slice(0, 8)}
          </small>
        </div>

        <strong>
          {money(order.total)}
        </strong>

      </div>

      {order.status !== "CANCELLED" && (

        <div className="tracking-steps">

          {STAGES.map((status, index) => (

            <div
              key={status}
              className={
                index <= currentIndex
                  ? "tracking-step completed"
                  : "tracking-step"
              }
            >

              <span>
                {index <= currentIndex
                  ? <CheckCircle2 size={15} />
                  : index + 1}
              </span>

              <small>
                {readable(status)}
              </small>

            </div>

          ))}

        </div>
      )}

      {order.can_cancel && (

        <button
          className="text-button danger"
          onClick={() =>
            onCancel(order.order_id)
          }
        >
          Cancel order
        </button>

      )}

    </section>
  );
}


// ==================================================
// MCP TOOL TRACE
// ==================================================

function ToolTrace({ tools = [] }) {
  if (!tools.length) return null;

  return (
    <details className="tool-trace">

      <summary>
        <Sparkles size={14} />

        MCP tools used ({tools.length})
      </summary>

      {tools.map((tool, index) => (

        <div
          className="tool-row"
          key={tool.call_id || index}
        >

          {tool.success === undefined ? (

            <Clock size={14} />

          ) : tool.success ? (

            <CheckCircle2
              size={14}
              color="#27814b"
            />

          ) : (

            <CircleAlert
              size={14}
              color="#c45037"
            />

          )}

          <span>{tool.name}</span>

          {tool.latency_ms != null && (

            <small>
              {Math.round(tool.latency_ms)} ms
            </small>

          )}

          {tool.error && (

            <div className="tool-error">
              {Array.isArray(tool.error)
                ? tool.error.join(" ")
                : tool.error}
            </div>

          )}

        </div>

      ))}

    </details>
  );
}


// ==================================================
// LIVE CART PANEL
// ==================================================

function CartPanel({
  cart,
  pending,
  preview,
  busy,
  onQuantity,
  onReview,
  onConfirm,
}) {

  // FIXED: Date.now is no longer called
  // directly during rendering.

  const [now, setNow] = useState(
    () => Date.now()
  );

  useEffect(() => {

    const timer = setInterval(() => {
      setNow(Date.now());
    }, 1000);

    return () => clearInterval(timer);

  }, []);


  const items = cart?.items || [];

  const expired = Boolean(
    preview?.expires_at &&
    Date.parse(preview.expires_at) <= now
  );

  const canConfirm =
    Boolean(pending) &&
    Boolean(preview) &&
    !expired &&
    cart?.checkout_ready;


  return (
    <aside className="cart-panel">

      <header className="cart-heading">

        <ShoppingBag size={23} />

        <h2>Your cart</h2>

        <span>
          {cart?.item_count || 0}
        </span>

      </header>

      {!items.length && (

        <div className="empty-cart">

          <ShoppingBag size={42} />

          <h3>Your cart is empty</h3>

          <p>
            Ask Genie to find something delicious.
          </p>

        </div>

      )}

      <div className="cart-list">

        {items.map((item) => (

          <article
            className="cart-item"
            key={item.dish.id}
          >

            <div
              className={
                item.dish.veg_type === "veg"
                  ? "food-dot veg"
                  : "food-dot nonveg"
              }
            />

            <div className="cart-item-info">

              <strong>
                {item.dish.name}
              </strong>

              <small>
                {item.restaurant_name}
              </small>

              <div className="quantity-row">

                <div className="quantity-control">

                  <button
                    aria-label="Decrease quantity"
                    disabled={busy}
                    onClick={() =>
                      onQuantity(
                        item.dish.id,
                        item.quantity - 1
                      )
                    }
                  >
                    <Minus size={13} />
                  </button>

                  <span>
                    {item.quantity}
                  </span>

                  <button
                    aria-label="Increase quantity"
                    disabled={
                      busy ||
                      item.quantity >= 99
                    }
                    onClick={() =>
                      onQuantity(
                        item.dish.id,
                        item.quantity + 1
                      )
                    }
                  >
                    <Plus size={13} />
                  </button>

                </div>

                <strong>
                  {money(item.line_total)}
                </strong>

              </div>

            </div>

          </article>

        ))}

      </div>

      <div className="cart-summary">

        <div className="summary-row">

          <span>Subtotal</span>

          <strong>
            {money(cart?.subtotal)}
          </strong>

        </div>

        <div className="summary-row">

          <span>Delivery fee</span>

          <strong>
            {money(cart?.delivery_fee)}
          </strong>

        </div>

        <div className="summary-row total">

          <span>Total</span>

          <strong>
            {money(cart?.total)}
          </strong>

        </div>

        {cart?.policy && (

          <p className="budget-line">
            Remaining budget:{" "}
            {money(cart.remaining_budget)}
          </p>

        )}

        {items.length > 0 && (

          <div className="eta">

            <Clock size={16} />

            Estimated delivery:{" "}
            {cart.eta_minutes} min

          </div>

        )}

        {cart?.violations?.map(
          (violation, index) => (

            <div
              className="error-banner"
              key={index}
            >
              {violation.message}
            </div>

          )
        )}

        {cart?.requires_extra_confirmation && (

          <div className="warning-banner">
            Orders above ₹2,000 require
            two confirmations.
          </div>

        )}

        {expired && pending && (

          <div className="warning-banner">
            This preview has expired.
            Review the cart again.
          </div>

        )}

        {canConfirm ? (

          <button
            className="primary-button full"
            disabled={busy}
            onClick={onConfirm}
          >

            {preview?.confirmation_stage === "FINAL"
              ? "Confirm again"
              : "Confirm order"}

            <ChevronRight size={17} />

          </button>

        ) : (

          <button
            className="primary-button full"
            disabled={
              busy ||
              !cart?.checkout_ready
            }
            onClick={onReview}
          >

            Review order

            <ChevronRight size={17} />

          </button>

        )}

        <small className="cart-note">
          No order is placed without your approval.
        </small>

      </div>

    </aside>
  );
}


// ==================================================
// MAIN WORKSPACE
// ==================================================

// Mirror explicit approvals for attaching the correct preview ID.
// The server remains authoritative for approvals and expiry.
const approvalWords = new Set([
  "yes", "yes please", "yes confirm", "yes place order", "confirm", "confirm order",
  "place order", "place the order", "proceed", "haan", "han", "ha", "haan kar do",
  "haan order kar do", "order kar do", "confirm kar do", "हाँ",
]);

function freshThread() {
  return {
    conversationId: null, messages: [], activeOrder: null, input: "",
    pending: null, preview: null, error: "", loading: false,
  };
}

function Workspace({
  token,
  onLogout,
}) {
  const [profile, setProfile] =
    useState(null);

  const [cart, setCart] =
    useState(null);

  const [conversations, setConversations] = useState([]);
  const [orders, setOrders] = useState([]);
  const [busy, setBusy] = useState(false);
  const [running, setRunning] = useState(null);
  const [recent, setRecent] = useState(null);

  // Keep the local key stable even when the first SSE event assigns a server ID.
  const [selected, select] = useState("initial");
  const [threads, setThreads] = useState({ initial: freshThread() });
  const { messages, conversationId, activeOrder, input, error, loading,
    pending: candidate, preview } = threads[selected];
  const pending = candidate && preview?.confirmation_id === candidate &&
    preview.cart?.cart_id === cart?.cart_id && preview.cart?.version === cart?.version &&
    preview.cart?.total === cart?.total ? candidate : null;
  const locked = busy || loading || !cart || !profile;

  // Each async callback retains the key from the render that started it.
  const patch = useCallback((fields) => {
    setThreads(all => {
      const thread = all[selected];
      const changes = typeof fields === "function" ? fields(thread) : fields;
      return { ...all, [selected]: { ...thread, ...changes } };
    });
  }, [selected]);
  const setError = useCallback(error => patch({ error }), [patch]);
  const setActiveOrder = useCallback(activeOrder => patch({ activeOrder }), [patch]);
  const setInput = value => patch(t => ({
    input: typeof value === "function" ? value(t.input) : value,
  }));
  const setMessages = update => patch(t => ({ messages: update(t.messages) }));
  const setConversationId = conversationId => patch({ conversationId });
  const setPending = pending => patch({ pending });
  const setPreview = preview => patch({ preview });

  const [modal, setModal] =
    useState(null);

  const [profileForm, setProfileForm] =
    useState(DEFAULT_PROFILE);

  const [listening, setListening] =
    useState(false);

  const [voiceLanguage, setVoiceLanguage] =
    useState("en-IN");

  // FIXED: Read the current hour through state,
  // not directly during component rendering.

  const [hour, setHour] = useState(
    () => new Date().getHours()
  );


  const busyRef = useRef(false);

  const chatController = useRef(null);

  const recognitionRef = useRef(null);

  const scrollRef = useRef(null);
  const follow = useRef(true);
  const cartRead = useRef(0);
  const listsVersion = useRef(0);
  const initialError = useCallback(error => {
    setThreads(all => ({ ...all, initial: { ...all.initial, error } }));
  }, []);


  // Update time-based recommendations once a minute.

  useEffect(() => {

    const timer = setInterval(() => {
      setHour(new Date().getHours());
    }, 60000);

    return () => clearInterval(timer);

  }, []);


  // ==================================================
  // LOAD CHAT AND ORDER HISTORY
  // ==================================================

  // FIXED: useCallback keeps refreshLists stable.

  const refreshLists = useCallback(
    async () => {

      const version = ++listsVersion.current;
      const [history, orderHistory] =
        await Promise.all([

          api("/api/chat/conversations", {
            token,
          }),

          api("/api/orders", {
            token,
          }),

        ]);

      if (listsVersion.current !== version) return;
      setConversations(
        history.conversations || []
      );

      setOrders(
        orderHistory.orders || []
      );

    },
    [token]
  );


  // ==================================================
  // INITIAL DATA LOADING
  // ==================================================

  useEffect(() => {

    let mounted = true;

    async function initialize() {

      try {

        const [userProfile, initialCart] =
          await Promise.all([

            getProfile(token),

            api("/api/cart", {
              token,
            }),

          ]);

        if (!mounted) return;

        setProfile(userProfile);

        setCart(initialCart);

        await refreshLists();

      } catch (error) {

        if (!mounted) return;

        initialError(error.message);

        if (error.status === 401) {

          onLogout();

        }
      }
    }

    initialize();

    return () => {

      mounted = false;

      chatController.current?.abort();

      recognitionRef.current?.abort();

      window.speechSynthesis?.cancel();

    };

  // FIXED: Complete dependency array.

  }, [
    token,
    onLogout,
    initialError,
    refreshLists,
  ]);


  // ==================================================
  // AUTO-SCROLL CHAT
  // ==================================================

  useEffect(() => {

    const pane = scrollRef.current;
    if (pane && follow.current) pane.scrollTop = pane.scrollHeight;
  }, [messages, selected, activeOrder?.status]);

  // ==================================================
  // LIVE ORDER TRACKING
  // ==================================================

  const activeOrderId = activeOrder?.order_id;

  useEffect(() => {

    if (!activeOrderId) return;

    const controller =
      new AbortController();

    streamEvents(
      `/api/orders/${activeOrderId}/stream`,

      {
        token,

        signal: controller.signal,

        onEvent: (event) => {

          if (controller.signal.aborted) return;
          if (event.type === "order_status") {

            setActiveOrder(event.order);

            setOrders((previous) =>
              previous.map((order) =>
                order.order_id ===
                event.order.order_id
                  ? event.order
                  : order
              )
            );

          }

          if (event.type === "error") {

            setError(event.message);

          }
        },
      }

    ).catch((error) => {

      if (error.name !== "AbortError") {

        setError(error.message);

      }

    });

    return () => controller.abort();

  }, [
    activeOrderId,
    setError,
    setActiveOrder,
    token,
  ]);


  function updateMessage(id, updater) {

    setMessages((previous) =>
      previous.map((message) =>
        message.id === id
          ? updater(message)
          : message
      )
    );

  }


  // ==================================================
  // SEND CHAT MESSAGE
  // ==================================================

  async function send(
    text = input,
    confirmationId = null
  ) {

    const message = text.trim();

    if (!message || busyRef.current || locked) return;
    const approval = approvalWords.has(message.toLowerCase().replace(/[^\w\u0900-\u097F]+/g, " ").trim());
    if (confirmationId && confirmationId !== pending) return;
    if (approval && candidate && (!pending || !(Date.parse(preview.expires_at) > Date.now()))) {
      setError("This preview has changed or expired. Review the cart again.");
      return;
    }
    setRunning(selected);
    setRecent(null);
    follow.current = true;

    cartRead.current++;
    busyRef.current = true;

    setBusy(true);

    setError("");

    if (text === input) setInput("");

    const assistantId =
      crypto.randomUUID();

    const body = {
      message,
      request_id: crypto.randomUUID(),
    };

    if (conversationId) {

      body.conversation_id =
        conversationId;

    }

    if (confirmationId) {

      body.confirmation_id =
        confirmationId;

    } else if (
      pending && approval
    ) {

      body.confirmation_id =
        pending;

    }

    setPending(null);

    setPreview(null);

    const userId = crypto.randomUUID();
    setMessages((previous) => [

      ...previous,

      {
        id: userId,
        role: "user",
        content: message,
        tools: [],
      },

      {
        id: assistantId,
        role: "assistant",
        content: "",
        tools: [],
      },

    ]);

    const controller =
      new AbortController();

    chatController.current = controller;

    let completed = false;

    try {

      await streamEvents(
        "/api/chat/stream",

        {
          method: "POST",

          token,

          body,

          signal: controller.signal,

          onEvent: (event) => {
            if (controller.signal.aborted) return;
            switch (event.type) {

              case "meta":

                setConversationId(
                  event.conversation_id
                );

                break;


              case "text_delta":

                updateMessage(
                  assistantId,

                  (current) => ({
                    ...current,

                    content:
                      current.content +
                      event.text,
                  })
                );

                break;


              case "tool_call":

                updateMessage(
                  assistantId,

                  (current) => ({
                    ...current,

                    tools: [

                      ...current.tools,

                      {
                        call_id: event.call_id,
                        name: event.name,
                        arguments: event.arguments,
                      },

                    ],
                  })
                );

                break;


              case "tool_result":

                updateMessage(
                  assistantId,

                  (current) => ({
                    ...current,

                    tools: current.tools.map(
                      (tool) =>

                        tool.call_id === event.call_id

                          ? {
                              ...tool,
                              success: event.success,
                              latency_ms: event.latency_ms,
                              error: event.error,
                            }

                          : tool
                    ),
                  })
                );

                break;


              case "cart":

                setCart(event.cart);

                break;


              case "preview":

                setPreview(event.preview);

                setCart(event.preview.cart);

                break;


              case "order":

                setActiveOrder(event.order);

                setPending(null);

                setPreview(null);

                break;


              case "error":

                setError(event.message);

                break;


              case "done":

                completed = true;

                setConversationId(
                  event.conversation_id
                );

                setPending(
                  event.pending_confirmation_id ||
                    null
                );

                updateMessage(
                  assistantId,

                  (current) => ({
                    ...current,
                    metrics: event.metrics,
                  })
                );

                break;


              default:

                break;
            }
          },
        }
      );

      if (!completed) {

        setError(
          "Connection interrupted. Check your cart " +
          "and order history before retrying."
        );

      }

    } catch (error) {
      setError(error.message + " Check your cart and orders before retrying.");
    } finally {
      if (!controller.signal.aborted) {
        // Reconcile interrupted streams without replaying a possible order.
        try {
          if (!completed) {
            patch({ pending: null, preview: null });
            setCart(await api("/api/cart", { token }));
          }
        } catch {
          setError("Cart refresh failed. Reload before checkout.");
          setCart(null);
        }
        setRunning(null);
        setRecent(selected);
        releaseWrite();
        chatController.current = null;
        refreshLists().catch(() => setError("Could not refresh history. Reload to retry."));
      }
    }
  }

  function releaseWrite() {
    busyRef.current = false;
    setBusy(false);
  }

  function beginWrite() {
    if (busyRef.current || locked) return false;
    cartRead.current++;
    busyRef.current = true;
    setBusy(true);
    return true;
  }

  function switchThread(key) {
    follow.current = true;
    select(key);
    // Discard a slow GET if a new action has started or the user switched again.
    if (!busyRef.current && cart) {
      const read = ++cartRead.current;
      api("/api/cart", { token }).then(updated => {
        if (cartRead.current === read) setCart(updated);
      }).catch(() => {
        if (cartRead.current !== read) return;
        setThreads(all => ({ ...all, [key]: {
          ...all[key], error: "Cart refresh failed. Reload before checkout.",
        } }));
        setCart(null);
      });
    }
    setRecent(old => old === key ? null : old);
  }

  function newConversation() {
    const key = crypto.randomUUID();
    setThreads(all => ({ ...all, [key]: freshThread() }));
    switchThread(key);
  }

  async function openConversation(id) {
    const cached = Object.keys(threads).find(key => threads[key].conversationId === id);
    if (cached && !threads[cached].loadFailed) {
      switchThread(cached);
      return;
    }
    const key = cached || crypto.randomUUID();
    setThreads(all => ({
      ...all, [key]: { ...freshThread(), conversationId: id, loading: true },
    }));
    switchThread(key);
    try {
      const data = await api(`/api/chat/conversations/${id}`, { token });
      const history = [...data.messages].reverse();
      const pending = data.pending_confirmation_id || null;
      const preview = pending && history.find(m =>
        m.details?.preview?.confirmation_id === pending
      )?.details.preview;
      const messages = data.messages.map(m => ({
        ...m, tools: m.details?.tool_trace || [],
      }));
      const activeOrder = history.find(m => m.details?.order)?.details.order || null;
      setThreads(all => ({ ...all, [key]: {
        ...all[key], loading: false, messages, activeOrder, pending, preview,
      } }));
    } catch (error) {
      setThreads(all => ({ ...all, [key]: {
        ...all[key], loadFailed: true, error: error.message + " Select the chat to retry.",
      } }));
    }
  }

  // ==================================================
  // CART OPERATIONS
  // ==================================================

  async function updateQuantity(
    dishId,
    quantity
  ) {

    if (!beginWrite()) return;

    try {

      const updated = await api(
        `/api/cart/items/${dishId}`,

        {
          token,

          method: "PUT",

          body: { quantity },

        }
      );

      setCart(updated);

      // Cart updates invalidate existing previews.

      setPending(null);

      setPreview(null);

    } catch (error) {

      setError(error.message);
    } finally {
      releaseWrite();
    }
  }

  // ==================================================
  // USER PROFILE MANAGEMENT
  // ==================================================

  function openProfile() {

    setProfileForm({
      ...DEFAULT_PROFILE,
      ...profile,
    });

    setModal("profile");

  }


  async function saveProfile(event) {

    event.preventDefault();

    if (!beginWrite()) return;

    try {

      await updateProfile(
        token,
        profilePayload(profileForm)
      );

      setProfile(
        await getProfile(token)
      );

      setCart(
        await api("/api/cart", { token })
      );

      setPending(null);

      setPreview(null);

      setModal(null);

    } catch (error) {

      setError(error.message);
    } finally {
      releaseWrite();
    }
  }

  // ==================================================
  // ORDER MANAGEMENT
  // ==================================================

  async function trackExistingOrder(
    orderId
  ) {

    try {

      const order = await api(
        `/api/orders/${orderId}`,
        { token }
      );

      setActiveOrder(order);

      setModal(null);

    } catch (error) {

      setError(error.message);

    }
  }


  async function cancelOrder(orderId) {

    const approved = window.confirm(
      "Cancel this order?"
    );

    if (!approved) return;

    try {

      const order = await api(
        `/api/orders/${orderId}/cancel`,

        {
          token,
          method: "POST",
        }
      );

      setActiveOrder(order);

      await refreshLists();

    } catch (error) {

      setError(error.message);

    }
  }


  // ==================================================
  // VOICE INPUT
  // ==================================================

  function startVoiceInput() {

    const SpeechRecognition =
      window.SpeechRecognition ||
      window.webkitSpeechRecognition;

    if (!SpeechRecognition) {

      setError(
        "Voice recognition is unavailable in this " +
        "browser. Try a supported browser or type."
      );

      return;
    }

    if (listening) {

      recognitionRef.current?.stop();

      return;

    }

    const recognition =
      new SpeechRecognition();

    recognitionRef.current =
      recognition;

    recognition.lang =
      voiceLanguage;

    recognition.interimResults =
      false;

    recognition.continuous =
      false;

    recognition.onstart = () =>

      setListening(true);

    recognition.onresult = (event) => {

      const transcript =
        event.results[0][0].transcript;

      // Only populate the message composer.
      // Never submit voice commands automatically.

      setInput(

        (previous) =>
          `${previous} ${transcript}`.trim()

      );

    };

    recognition.onerror = () => {

      setListening(false);

      setError(
        "Voice recognition failed. " +
        "Check microphone permissions."
      );

    };

    recognition.onend = () =>

      setListening(false);

    try {

      recognition.start();

    } catch (error) {

      setListening(false);

      setError(error.message);

    }
  }


  // ==================================================
  // SPEECH PLAYBACK
  // ==================================================

  function speak(text) {

    if (!window.speechSynthesis) {

      setError(
        "Speech playback is unavailable."
      );

      return;

    }

    window.speechSynthesis.cancel();

    const utterance =
      new SpeechSynthesisUtterance(text);

    utterance.lang =
      voiceLanguage;

    window.speechSynthesis.speak(
      utterance
    );

  }


  // ==================================================
  // TIME-BASED FOOD RECOMMENDATIONS
  // ==================================================

  // Uses the hour state declared above.

  const mealPrompt =
    hour < 11

      ? "Suggest a good breakfast"

      : hour < 16

        ? "Find lunch within 30 minutes"

        : "Suggest something for dinner";


  const prompts = [

    {
      icon: <Flame size={19} />,

      label: "Spicy under ₹300",

      message:
        "Order something spicy under ₹300",
    },

    {
      icon: <Leaf size={19} />,

      label: "Vegetarian and safe",

      message:
        "Find vegetarian food that matches my allergies",
    },

    {
      icon: <Clock size={19} />,

      label: mealPrompt,

      message: mealPrompt,
    },

    {
      icon: <MessageCircle size={19} />,

      label: "My usual",

      message: "What is my usual order?",
    },

  ];


  // ==================================================
  // WORKSPACE UI
  // ==================================================

  return (
    <main className="workspace">

      {/* =====================================
          SIDEBAR
      ===================================== */}

      <aside className="sidebar">

        <Brand />

        <button
          className="primary-button full new-chat"
          onClick={newConversation}
        >

          <Plus size={19} />

          New chat

        </button>

        <div className="sidebar-history">

          <h3>Conversations</h3>
          {Object.entries(threads).map(([key, t]) => (
            !conversations.some(c => c.id === t.conversationId) &&
            (t.input.trim() || t.messages.length > 0) ? (
              <button key={key} className={key === selected ? "history-item active" : "history-item"}
                onClick={() => switchThread(key)}>
                <MessageCircle size={16} />
                <span>{(t.messages[0]?.content || "Draft · " + t.input).slice(0, 42)}</span>
              </button>
            ) : null
          ))}

          {!conversations.length && !Object.values(threads).some(t => t.input || t.messages.length) && (

            <p className="muted">
              Your chats will appear here.
            </p>

          )}

          {conversations.map((conversation) => (

            <button

              key={conversation.id}

              className={
                conversation.id === conversationId

                  ? "history-item active"

                  : "history-item"
              }

              onClick={() =>
                openConversation(
                  conversation.id
                )
              }

            >

              <MessageCircle size={16} />

              <span>
                {conversation.title}
              </span>

            </button>

          ))}

        </div>

        <nav className="sidebar-footer">

          <button
            onClick={() => setModal("orders")}
          >

            <Package size={19} />

            My orders

          </button>

          <button
            disabled={!profile}
            onClick={openProfile}
          >

            <Settings size={19} />

            Profile

          </button>

          <button onClick={onLogout}>

            <LogOut size={19} />

            Sign out

          </button>

        </nav>

      </aside>


      {/* =====================================
          MAIN CHAT PANEL
      ===================================== */}

      <section className="chat-panel">

        <header className="chat-header">

          <div>

            <h2>

              <Sparkles size={20} />

              Genie

            </h2>

            <small>
              Your personal food assistant
            </small>

          </div>

          <GroupMeal token={token} disabled={locked} Modal={Modal}
            beginTransfer={beginWrite} endTransfer={releaseWrite}
            onTransfer={(updated) => {
              setCart(updated);
              setPending(null);
              setPreview(null);
            }}
          />
          <div className="location">

            <MapPin size={17} />

            {
              profile?.city ||
              "Delivery city"
            }

          </div>

        </header>


        {running && (
          <div className="genie-progress">
            <span role="status">
              {running === selected ? "Genie is working…" : "Genie is working in another chat…"}
            </span>
            {running !== selected && (
              <button onClick={() => switchThread(running)}>View progress</button>
            )}
          </div>
        )}
        {!running && recent && recent !== selected && (
          <div className="genie-progress">
            <span role="status">{threads[recent].error ? "Chat needs attention" : "Reply ready"}</span>
            <button onClick={() => switchThread(recent)}>Open chat</button>
          </div>
        )}
        {/* Error feedback */}

        {error && (

          <div className="error-banner chat-error">

            <span>{error}</span>

            <button

              className="icon-button"

              aria-label="Dismiss error"

              onClick={() => setError("")}

            >

              <X size={17} />

            </button>

          </div>

        )}


        <div className="chat-scroll" ref={scrollRef} onScroll={event => {
          const el = event.currentTarget;
          follow.current = el.scrollHeight - el.scrollTop - el.clientHeight < 56;
        }}>
          {loading && !error && <p role="status">Loading conversation…</p>}

          {/* Welcome screen */}

          {!loading && !messages.length && !activeOrder && (

            <section className="welcome">

              <div className="welcome-icon">

                <Sparkles size={37} />

              </div>

              <h1>
                What are you craving?
              </h1>

              <p>
                Tell me your preferences.
                I'll find food that fits.
              </p>

              {profile && (

                <div className="preferences">

                  <span>

                    <Leaf size={14} />

                    {readable(profile.diet)}

                  </span>

                  <span>

                    Budget {money(profile.budget)}

                  </span>

                  {!!profile.allergens?.length && (

                    <span>

                      Avoiding{" "}

                      {profile.allergens.join(", ")}

                    </span>

                  )}

                </div>

              )}

              <div className="prompt-grid">

                {prompts.map((prompt) => (

                  <button

                    key={prompt.label}

                    className="prompt-card"

                    disabled={locked}
                    onClick={() =>
                      send(prompt.message)
                    }

                  >

                    {prompt.icon}

                    <span>
                      {prompt.label}
                    </span>

                    <ChevronRight size={16} />

                  </button>

                ))}

              </div>

            </section>

          )}


          {/* Conversation messages */}

          {messages.map((message) => (

            <article

              key={message.id}

              className={
                `message ${message.role}`
              }

            >

              {message.role === "assistant" && (

                <div className="assistant-avatar">

                  <Sparkles size={17} />

                </div>

              )}

              <div className="message-content">

                {message.role === "assistant" ? (

                  <>

                    <ToolTrace
                      tools={message.tools}
                    />

                    <ReactMarkdown

                      components={{

                        a: ({ children }) => (
                          <span>{children}</span>
                        ),

                        img: () => null,

                      }}

                    >

                      {
                        message.content ||

                        (
                          running === selected
                            ? "Working on your request..."

                            : "No response received."
                        )
                      }

                    </ReactMarkdown>

                    {!!message.content && (

                      <button

                        className="speak-button"

                        title="Read response aloud"

                        onClick={() =>
                          speak(message.content)
                        }

                      >

                        <Volume2 size={15} />

                        Listen

                      </button>

                    )}

                  </>

                ) : (

                  <div className="user-text">

                    {message.content}

                  </div>

                )}

                {message.metrics && (

                  <small className="metrics">

                    {
                      message.metrics.tool_calls
                    } MCP calls ·{" "}

                    {
                      (
                        message.metrics.latency_ms /
                        1000
                      ).toFixed(1)
                    }s

                  </small>

                )}

              </div>

            </article>

          ))}


          {/* Live order tracking */}

          <OrderTracker

            order={activeOrder}

            onCancel={cancelOrder}

          />



        </div>


        {/* =====================================
            CHAT COMPOSER
        ===================================== */}

        <footer className="composer-area">

          <form

            className="composer"

            onSubmit={(event) => {

              event.preventDefault();

              send(input);

            }}

          >

            <textarea

              rows={1}

              value={input}

              maxLength={2000}

              disabled={loading}
              placeholder={running ? "Draft your next message…" : "Ask Genie for anything delicious..."}

              onChange={(event) =>
                setInput(event.target.value)
              }

              onKeyDown={(event) => {

                if (
                  event.key === "Enter" &&
                  !event.shiftKey
                ) {

                  event.preventDefault();

                  send(input);

                }

              }}

            />

            <button

              type="button"

              className={
                listening

                  ? "icon-button listening"

                  : "icon-button"
              }

              aria-label="Voice input"

              disabled={loading}
              onClick={startVoiceInput}

            >

              <Mic size={21} />

            </button>

            <button

              className="send-button"

              aria-label="Send message"

              disabled={
                locked ||
                !input.trim()
              }

            >

              <ArrowUp size={23} />

            </button>

          </form>

          <div className="composer-footer">

            <span>

              {listening

                ? "Listening..."

                : running ? "Send when Genie finishes. All chats share one cart."
                : "Orders require explicit confirmation."}

            </span>

            <select

              aria-label="Voice language"

              value={voiceLanguage}

              onChange={(event) =>
                setVoiceLanguage(
                  event.target.value
                )
              }

            >

              <option value="en-IN">
                English / India
              </option>

              <option value="hi-IN">
                Hindi
              </option>

            </select>

          </div>

        </footer>

      </section>


      {/* =====================================
          LIVE CART
      ===================================== */}

      <CartPanel

        cart={cart}

        pending={pending}

        preview={preview}

        busy={locked}

        onQuantity={updateQuantity}

        onReview={() =>
          send("Preview my current cart")
        }

        onConfirm={() =>
          send("yes", pending)
        }

      />


      {/* =====================================
          PROFILE MODAL
      ===================================== */}

      {modal === "profile" && (

        <Modal

          title="Your food preferences"

          onClose={() => setModal(null)}

        >

          <form onSubmit={saveProfile}>

            <ProfileFields

              value={profileForm}

              onChange={setProfileForm}

            />

            <button
              className="primary-button full"
              disabled={locked}
            >
              {running ? "Save after Genie finishes" : "Save preferences"}

            </button>

          </form>

        </Modal>

      )}


      {/* =====================================
          ORDER HISTORY MODAL
      ===================================== */}

      {modal === "orders" && (

        <Modal

          title="My orders"

          onClose={() => setModal(null)}

        >

          {!orders.length && (

            <p>
              You have no previous orders.
            </p>

          )}

          {orders.map((order) => (

            <article

              className="order-history-item"

              key={order.order_id}

            >

              <div>

                <strong>
                  Order #{order.order_id?.slice(0, 8)}
                </strong>

                <p>

                  {
                    order.items
                      ?.map(
                        (item) => item.dish_name
                      )
                      .join(", ")
                  }

                </p>

                <small>

                  {readable(order.status)} ·{" "}

                  {money(order.total)}

                </small>

              </div>

              <button

                className="secondary-button"

                onClick={() =>
                  trackExistingOrder(
                    order.order_id
                  )
                }

              >

                Track

              </button>

            </article>

          ))}

        </Modal>

      )}

    </main>
  );
}


// ==================================================
// APPLICATION ROOT
// ==================================================

export default function App() {

  const [token, setToken] = useState(

    () =>
      sessionStorage.getItem(
        "twiggy_token"
      ) || ""

  );


  // Stable authentication callback.

  const handleLogin = useCallback(
    (newToken) => {

      sessionStorage.setItem(
        "twiggy_token",
        newToken
      );

      setToken(newToken);

    },
    []
  );


  // FIXED: Stable logout callback.

  const handleLogout = useCallback(
    () => {

      sessionStorage.removeItem(
        "twiggy_token"
      );

      if (window.location.hash.startsWith("#meal=")) {
        window.history.replaceState(null, "", window.location.pathname + window.location.search);
      }
      setToken("");

    },
    []
  );


  return token ? (

    <Workspace

      key={token}

      token={token}

      onLogout={handleLogout}

    />

  ) : (

    <AuthPage

      onLogin={handleLogin}

    />

  );
}
