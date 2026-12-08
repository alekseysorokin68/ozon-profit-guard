from aiogram.fsm.state import State, StatesGroup


class OnboardingState(StatesGroup):
    name = State()
    client_id = State()
    api_key = State()
    tax_rate = State()
