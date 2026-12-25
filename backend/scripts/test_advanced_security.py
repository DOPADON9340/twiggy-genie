import asyncio
import math

from datetime import datetime, timezone
from uuid import UUID

from scripts.test_live_guardrails import (
    user,
    call,
    rejected,
    require,
)


# ==================================================
# OUTPUT HELPERS
# ==================================================


def passed(message):
    print(f"[PASS] {message}", flush=True)


def heading(message):
    print("\n" + "=" * 60)
    print(message)
    print("=" * 60, flush=True)


def validate_confirmation_id(value):

    require(
        bool(value),
        "Confirmation ID is missing",
    )

    try:
        UUID(str(value))

    except (ValueError, TypeError):
        raise RuntimeError(
            "Invalid confirmation ID format"
        ) from None

    return str(value)


def get_second_confirmation_id(response):

    confirmation_id = response.get(
        "confirmation_id"
    )

    if confirmation_id:
        return confirmation_id

    nested_fields = [
        "preview",
        "confirmation",
        "additional_confirmation",
        "second_preview",
        "order_preview",
    ]

    for field in nested_fields:

        nested = response.get(field)

        if isinstance(nested, dict):

            confirmation_id = nested.get(
                "confirmation_id"
            )

            if confirmation_id:
                return confirmation_id

    return response.get(
        "new_confirmation_id"
    )


def get_order_id(response):

    order_id = response.get("order_id")

    if order_id:
        return order_id

    order = response.get("order")

    if isinstance(order, dict):

        return (
            order.get("order_id")
            or order.get("id")
        )

    return None


# ==================================================
# FIND SUITABLE DISH
# ==================================================


async def find_dish(session):

    print("\nSearching for suitable dishes...")

    search = await call(
        session,
        "search_restaurants",
        city="Bengaluru",
        diet="veg",
        limit=10,
    )

    dishes = []

    for result in search["results"]:

        restaurant = result["restaurant"]

        if not restaurant["is_open"]:
            continue

        for dish in result["matched_dishes"]:

            if (
                dish["veg_type"] == "veg"
                and 201 <= dish["price"] <= 900
            ):

                dishes.append(dish)

    require(
        bool(dishes),
        "No suitable vegetarian dishes available",
    )

    selected_dish = max(
        dishes,
        key=lambda dish: dish["price"],
    )

    return selected_dish


# ==================================================
# TEST 1: HIGH-VALUE DOUBLE CONFIRMATION
# ==================================================


async def test_high_value_order():

    heading(
        "TEST 1: DOUBLE CONFIRMATION ABOVE RS.2000"
    )

    async with user(budget=5000) as session:

        # ------------------------------------------
        # FIND DISH
        # ------------------------------------------

        dish = await find_dish(session)

        quantity = math.ceil(
            2001 / dish["price"]
        )

        print(f"Dish: {dish['name']}")
        print(f"Dish ID: {dish['id']}")
        print(f"Price: Rs.{dish['price']}")
        print(f"Quantity: {quantity}")

        # ------------------------------------------
        # ADD HIGH-VALUE CART
        # ------------------------------------------

        await call(
            session,
            "add_to_cart",
            dish_id=dish["id"],
            quantity=quantity,
        )

        cart = await call(
            session,
            "view_cart",
        )

        print(f"Subtotal: Rs.{cart['subtotal']}")

        print(
            f"Delivery fee: Rs.{cart['delivery_fee']}"
        )

        print(f"Cart total: Rs.{cart['total']}")

        require(
            cart["total"] > 2000,
            "Cart total must exceed Rs.2000",
        )

        passed("High-value cart created")

        require(
            cart["requires_extra_confirmation"] is True,
            "Extra confirmation flag missing",
        )

        passed("High-value order detected")

        require(
            cart["checkout_ready"] is True,
            "High-value cart is not checkout ready",
        )

        passed("Cart ready for checkout")

        require(
            not cart["violations"],
            "Unexpected cart policy violations",
        )

        passed("No cart policy violations")

        # ------------------------------------------
        # INITIAL ORDER PREVIEW
        # ------------------------------------------

        preview = await call(
            session,
            "preview_order",
        )

        first_id = validate_confirmation_id(
            preview.get("confirmation_id")
        )

        passed("Initial confirmation generated")

        require(
            preview.get("expires_at") is not None,
            "Initial confirmation expiry missing",
        )

        passed("Initial confirmation expiry present")

        preview_cart = preview.get("cart")

        require(
            isinstance(preview_cart, dict),
            "Order preview cart missing",
        )

        require(
            preview_cart["total"] == cart["total"],
            "Initial preview total mismatch",
        )

        passed("Initial preview total verified")

        # ------------------------------------------
        # FIRST HUMAN CONFIRMATION
        # ------------------------------------------

        heading("HIGH-VALUE SIMULATED ORDER")

        print(f"Dish: {dish['name']}")
        print(f"Quantity: {quantity}")
        print(f"Total: Rs.{cart['total']}")

        print(
            f"Delivery ETA: "
            f"{cart['eta_minutes']} minutes"
        )

        print(
            "Confirmation stage:",
            preview.get("confirmation_stage"),
        )

        print(
            "Expires at:",
            preview.get("expires_at"),
        )

        print(
            "\nThis simulated order exceeds Rs.2000."
        )

        print(
            "Two separate approvals are required."
        )

        answer = await asyncio.to_thread(
            input,
            "\nApprove first confirmation? Type YES: ",
        )

        if answer.strip().upper() != "YES":

            print(
                "\n[STOPPED] First confirmation declined"
            )

            return False

        # ------------------------------------------
        # FIRST PLACE_ORDER CALL
        # ------------------------------------------

        first_response = await call(
            session,
            "place_order",
            confirmation_id=first_id,
        )

        # ------------------------------------------
        # UPDATED RESPONSE VALIDATION
        # ------------------------------------------

        heading("FIRST CONFIRMATION RESPONSE")

        print(
            "Response fields:",
            list(first_response.keys()),
        )

        result_status = str(
            first_response.get("result", "")
        ).strip().lower()

        response_message = first_response.get(
            "message",
            "",
        )

        print("Result:", result_status)

        print(
            "Message:",
            response_message,
        )

        print(
            "Order created:",
            bool(get_order_id(first_response)),
        )

        print(
            "Confirmation ID received:",
            bool(
                first_response.get(
                    "confirmation_id"
                )
            ),
        )

        print(
            "Preview received:",
            bool(first_response.get("preview")),
        )

        second_preview = first_response.get(
            "preview"
        )

        if isinstance(second_preview, dict):

            print(
                "Second confirmation stage:",
                second_preview.get(
                    "confirmation_stage"
                ),
            )

            print(
                "Second confirmation expiry:",
                second_preview.get("expires_at"),
            )

        # Verify no order was created prematurely.

        require(
            not get_order_id(first_response)
            and not first_response.get("order"),
            (
                "SECURITY FAILURE: Order created "
                "before second confirmation"
            ),
        )

        passed(
            "First confirmation did not place order"
        )

        # The backend returns the confirmation
        # state through its result field.

        require(
            result_status
            == "additional_confirmation_required",
            (
                "Unexpected first confirmation result: "
                f"{result_status!r}. "
                "Expected additional_confirmation_required"
            ),
        )

        passed("Second confirmation requested")

        # ------------------------------------------
        # EXTRACT SECOND CONFIRMATION ID
        # ------------------------------------------

        second_id = get_second_confirmation_id(
            first_response
        )

        second_id = validate_confirmation_id(
            second_id
        )

        passed("Second confirmation ID received")

        require(
            second_id != first_id,
            (
                "Second confirmation ID must "
                "differ from initial confirmation ID"
            ),
        )

        passed(
            "Fresh second confirmation ID generated"
        )

        # ------------------------------------------
        # VERIFY CART AFTER FIRST APPROVAL
        # ------------------------------------------

        current_cart = await call(
            session,
            "view_cart",
        )

        require(
            current_cart["total"] == cart["total"],
            "Cart total changed after first approval",
        )

        require(
            current_cart["items"] == cart["items"],
            "Cart items changed after first approval",
        )

        require(
            current_cart["item_count"]
            == cart["item_count"],
            "Cart quantity changed after first approval",
        )

        passed(
            "Cart preserved after first confirmation"
        )

        # Verify second preview when provided.

        if isinstance(second_preview, dict):

            second_cart = second_preview.get("cart")

            if isinstance(second_cart, dict):

                require(
                    second_cart["total"]
                    == cart["total"],
                    "Second preview total mismatch",
                )

                passed(
                    "Second preview total verified"
                )

        # ------------------------------------------
        # SECOND HUMAN CONFIRMATION
        # ------------------------------------------

        heading("SECOND CONFIRMATION REQUIRED")

        print(f"Dish: {dish['name']}")
        print(f"Quantity: {quantity}")
        print(f"Subtotal: Rs.{cart['subtotal']}")

        print(
            f"Delivery fee: Rs.{cart['delivery_fee']}"
        )

        print(f"Final total: Rs.{cart['total']}")

        print(
            f"Delivery ETA: "
            f"{cart['eta_minutes']} minutes"
        )

        print(
            "\nThis order exceeds Rs.2000."
        )

        print(
            "Please review the final amount carefully."
        )

        answer = await asyncio.to_thread(
            input,
            "\nApprove final simulated order? Type YES: ",
        )

        if answer.strip().upper() != "YES":

            print(
                "\n[STOPPED] Second confirmation declined"
            )

            return False

        # ------------------------------------------
        # FINAL ORDER PLACEMENT
        # ------------------------------------------

        placed = await call(
            session,
            "place_order",
            confirmation_id=second_id,
        )

        order_id = get_order_id(placed)

        print(
            "\nFinal placement result:",
            placed.get("result"),
        )

        print(
            "Final placement message:",
            placed.get("message"),
        )

        require(
            bool(order_id),
            (
                "Order was not placed "
                "after second approval"
            ),
        )

        passed(
            "Order placed after both confirmations"
        )

        print(f"Order ID: {order_id}")

        # ------------------------------------------
        # VERIFY PLACED ORDER
        # ------------------------------------------

        tracked = await call(
            session,
            "track_order",
            order_id=str(order_id),
        )

        print(
            "Order status:",
            tracked.get("status"),
        )

        require(
            tracked["total"] == cart["total"],
            "Placed order total mismatch",
        )

        passed(
            "Order total matches approved amount"
        )

        require(
            tracked["status"] in {
                "PLACED",
                "ACCEPTED",
                "PREPARING",
                "OUT_FOR_DELIVERY",
                "DELIVERED",
            },
            "Unexpected placed order status",
        )

        passed("Valid order status received")

        # ------------------------------------------
        # CANCEL SIMULATED ORDER
        # ------------------------------------------

        cancelled = await call(
            session,
            "cancel_order",
            order_id=str(order_id),
        )

        require(
            cancelled["status"] in {
                "CANCELLED",
                "CANCELED",
            },
            "High-value test order cancellation failed",
        )

        passed("High-value test order cancelled")

        # ------------------------------------------
        # VERIFY CART RESET
        # ------------------------------------------

        empty_cart = await call(
            session,
            "view_cart",
        )

        require(
            empty_cart["item_count"] == 0,
            "Cart was not cleared after checkout",
        )

        passed("Cart cleared after checkout")

        # ==========================================
        # TEST 2: REPLAY PREVENTION
        # ==========================================

        heading(
            "TEST 2: CONFIRMATION REPLAY PREVENTION"
        )

        # Refill the cart so that an empty cart
        # cannot explain a rejected confirmation.

        await call(
            session,
            "add_to_cart",
            dish_id=dish["id"],
            quantity=quantity,
        )

        replay_cart = await call(
            session,
            "view_cart",
        )

        require(
            replay_cart["checkout_ready"] is True,
            "Replay test cart is not checkout ready",
        )

        passed("Replay test cart prepared")

        # Attempt to reuse final confirmation.

        await rejected(
            session,
            "Used final confirmation rejected",
            "place_order",
            (
                r"confirmation|expired|invalid|"
                r"used|stale|consumed|not.found"
            ),
            confirmation_id=second_id,
        )

        # Attempt to reuse initial confirmation.

        await rejected(
            session,
            "Used initial confirmation rejected",
            "place_order",
            (
                r"confirmation|expired|invalid|"
                r"used|stale|consumed|not.found"
            ),
            confirmation_id=first_id,
        )

        passed("Confirmation replay attempts rejected")

        return True


# ==================================================
# TEST 3: EXPIRED CONFIRMATION
# ==================================================


async def test_expired_confirmation():

    heading(
        "TEST 3: EXPIRED CONFIRMATION REJECTION"
    )

    async with user(budget=1500) as session:

        dish = await find_dish(session)

        print(f"Dish: {dish['name']}")
        print(f"Price: Rs.{dish['price']}")

        # ------------------------------------------
        # PREPARE CART
        # ------------------------------------------

        await call(
            session,
            "add_to_cart",
            dish_id=dish["id"],
            quantity=1,
        )

        cart = await call(
            session,
            "view_cart",
        )

        require(
            cart["checkout_ready"] is True,
            "Expiry test cart is not checkout ready",
        )

        passed("Expiry test cart prepared")

        # ------------------------------------------
        # GENERATE CONFIRMATION
        # ------------------------------------------

        preview = await call(
            session,
            "preview_order",
        )

        confirmation_id = validate_confirmation_id(
            preview.get("confirmation_id")
        )

        expires_at = datetime.fromisoformat(
            preview["expires_at"].replace(
                "Z",
                "+00:00",
            )
        )

        if expires_at.tzinfo is None:

            expires_at = expires_at.replace(
                tzinfo=timezone.utc
            )

        now = datetime.now(timezone.utc)

        remaining = (
            expires_at - now
        ).total_seconds()

        require(
            0 < remaining <= 600,
            (
                "Unexpected confirmation expiry "
                f"duration: {remaining:.2f} seconds"
            ),
        )

        passed("Confirmation and expiry generated")

        print("\nExpiry details")

        print(
            "Current UTC time:",
            now.isoformat(),
        )

        print(
            "Expiry UTC time:",
            expires_at.isoformat(),
        )

        print(
            f"Remaining time: "
            f"{math.ceil(remaining)} seconds"
        )

        print(
            "\nWaiting for confirmation to expire..."
        )

        print(
            "Keep this terminal open."
        )

        # ------------------------------------------
        # WAIT FOR EXPIRY WITH PROGRESS UPDATES
        # ------------------------------------------

        while True:

            current_time = datetime.now(
                timezone.utc
            )

            seconds_left = (
                expires_at - current_time
            ).total_seconds()

            if seconds_left <= 0:
                break

            print(
                f"Time remaining: "
                f"{math.ceil(seconds_left)} seconds",
                flush=True,
            )

            await asyncio.sleep(
                min(30, seconds_left)
            )

        # Small buffer for clock differences.

        await asyncio.sleep(3)

        print("\nConfirmation expiry time reached.")

        # ------------------------------------------
        # TEST EXPIRED CONFIRMATION
        # ------------------------------------------

        await rejected(
            session,
            "Expired confirmation rejected",
            "place_order",
            (
                r"expired|confirmation|"
                r"invalid|stale|not.found"
            ),
            confirmation_id=confirmation_id,
        )

        # ------------------------------------------
        # VERIFY CART PRESERVATION
        # ------------------------------------------

        final_cart = await call(
            session,
            "view_cart",
        )

        require(
            final_cart["item_count"] == 1,
            "Cart quantity changed after expiry",
        )

        require(
            final_cart["total"] == cart["total"],
            "Cart total changed after expiry",
        )

        require(
            final_cart["items"] == cart["items"],
            "Cart items changed after expiry",
        )

        passed("Cart preserved after expiry")

        # ------------------------------------------
        # VERIFY FRESH PREVIEW GENERATION
        # ------------------------------------------

        fresh_preview = await call(
            session,
            "preview_order",
        )

        fresh_id = validate_confirmation_id(
            fresh_preview.get("confirmation_id")
        )

        require(
            fresh_id != confirmation_id,
            "Expired confirmation ID was reused",
        )

        passed(
            "Fresh confirmation generated after expiry"
        )

        return True


# ==================================================
# MAIN TEST RUNNER
# ==================================================


async def main():

    heading(
        "TWIGGY GENIE ADVANCED SECURITY TEST"
    )

    started = datetime.now(timezone.utc)

    high_value_completed = (
        await test_high_value_order()
    )

    if not high_value_completed:

        print(
            "\nAdvanced security tests incomplete."
        )

        return

    expiry_completed = (
        await test_expired_confirmation()
    )

    if not expiry_completed:

        print(
            "\nExpiry security test incomplete."
        )

        return

    finished = datetime.now(timezone.utc)

    elapsed = (
        finished - started
    ).total_seconds()

    heading(
        "ADVANCED SECURITY TESTS PASSED"
    )

    print("High-value detection: PASSED")
    print("Initial order preview: PASSED")
    print("First approval validation: PASSED")
    print("Second confirmation request: PASSED")
    print("Fresh confirmation ID: PASSED")
    print("Double confirmation: PASSED")
    print("Approved order amount: PASSED")
    print("Order cancellation: PASSED")
    print("Cart reset: PASSED")
    print("Confirmation replay rejection: PASSED")
    print("Expired confirmation rejection: PASSED")
    print("Cart preservation: PASSED")
    print("Fresh preview after expiry: PASSED")

    print(
        f"\nTotal elapsed time: "
        f"{elapsed:.2f} seconds"
    )

    print(
        "Elapsed time includes approval "
        "and expiry waiting."
    )


# ==================================================
# EXECUTION
# ==================================================


def print_errors(error):

    if isinstance(error, BaseExceptionGroup):

        for nested_error in error.exceptions:
            print_errors(nested_error)

    else:

        print(
            f"\n[FAILED] "
            f"{type(error).__name__}: {error}"
        )


if __name__ == "__main__":

    try:

        asyncio.run(main())

    except KeyboardInterrupt:

        print("\nTest interrupted by user.")

        raise SystemExit(130)

    except Exception as error:

        heading("ADVANCED SECURITY TEST FAILED")

        print_errors(error)

        raise SystemExit(1)