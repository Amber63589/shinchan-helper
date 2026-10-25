"""Single-loop ninja state machine: deadlines are data, never callbacks."""
class NinjaFlow:
    def __init__(self, record=lambda event: None):
        self.state = 'NINJA_IDLE'
        self.token = 0
        self.deadline = None
        self.retries = 0
        self.target = None
        self.last_scene = None
        self.record = record

    def log(self, event, **values):
        self.record(dict(event='ninja_' + event, mode='NINJA', token=self.token, **values))

    def transition(self, state):
        if state != self.state:
            old = self.state
            self.token += 1
            self.state = state
            self.log('state', previous=old, state=state)

    def cancel_retry(self):
        if self.deadline is not None:
            self.log('cancel_pink_retry')
        self.deadline = None
        self.retries = 0

    def suspend(self):
        # Preserve the reward latch, but revoke any prepared action.
        self.token += 1
        self.target = None

    def valid(self, plan):
        return plan is not None and plan[0] == self.token and plan[1] == self.state

    def observe(self, scene, action, now):
        previous = self.target
        self.target = None
        if scene == 'ninja_running':
            if self.last_scene != scene:
                self.log('gameplay_detected')
            self.cancel_retry()
            self.transition('NINJA_PLAYING')
        elif scene not in {'known_wheel_start', 'reward_claim'}:
            if self.last_scene != scene:
                self.log('unknown_screen', scene=scene)
        self.last_scene = scene
        expected = {'known_wheel_start': 'wheel_start', 'reward_claim': 'blue_claim'}.get(scene)
        if action is None or expected is None or action[0] != 'click' or action[3] != expected:
            return None
        self.target = (scene, action, now)
        stable = (previous is not None and previous[0] == scene
                  and 0 < now - previous[2] <= 10
                  and abs(previous[1][1] - action[1]) <= 4
                  and abs(previous[1][2] - action[2]) <= 4)
        if not stable:
            return None
        if scene == 'reward_claim':
            if self.state == 'NINJA_WAIT_NEXT':
                return None  # Same reward remains visible; no repeated click.
            self.cancel_retry()
            self.transition('NINJA_REWARD')
            self.log('reward_detected')
        elif self.state == 'NINJA_WAIT_START':
            if self.deadline is None or now < self.deadline:
                return None
        else:
            self.cancel_retry()
            self.transition('NINJA_READY')
            self.log('pink_stable')
        return (self.token, self.state, action)

    def sent(self, plan, now):
        if not self.valid(plan):
            self.log('stale_retry_ignored')
            return False
        self.token += 1 # Consume input permission even when retry keeps the same state.
        if plan[2][3] == 'blue_claim':
            self.log('click_reward', x=plan[2][1], y=plan[2][2])
            self.transition('NINJA_WAIT_NEXT')
        else:
            retry = self.state == 'NINJA_WAIT_START'
            if retry:
                self.retries += 1
                self.log('pink_retry', retry=self.retries, x=plan[2][1], y=plan[2][2])
            else:
                self.log('click_pink', x=plan[2][1], y=plan[2][2])
            self.transition('NINJA_WAIT_START')
            self.deadline = now + (15 if self.retries == 0 else 30 if self.retries == 1 else 60)
        self.target = None
        return True
