"""UI actions tested without a display or a game process."""
import queue
import unittest
from unittest.mock import Mock, patch

from app import Panel
from core import Game


class Variable:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class PanelTests(unittest.TestCase):
    def panel(self):
        panel = Panel.__new__(Panel)
        panel.root = Mock()
        panel.game = Mock()
        panel.enabled = Variable(False)
        panel.status = Variable('已关闭')
        panel.connection = Variable('已连接')
        panel.switch = Mock()
        panel.connect_button = Mock()
        panel.pending = queue.Queue()
        panel.timer = 'timer'
        return panel

    def test_switch_only_calls_teleport_methods(self):
        panel = self.panel()
        panel.enabled.set(True)
        panel.toggle()
        panel.enabled.set(False)
        panel.toggle()
        self.assertEqual([c[0] for c in panel.game.method_calls],
                         ['start_teleport_unlock', 'stop_teleport_unlock'])

    def test_enable_failure_stops_and_clears_switch(self):
        panel = self.panel()
        panel.enabled.set(True)
        panel.game.start_teleport_unlock.side_effect = RuntimeError('bad version')
        with patch('app.messagebox.showerror') as show:
            panel.toggle()
        self.assertFalse(panel.enabled.get())
        panel.game.stop_teleport_unlock.assert_called_once()
        show.assert_called_once()

    def test_close_restores_before_destroying_window(self):
        panel = self.panel()
        panel.enabled.set(True)
        events = []
        panel.game.close.side_effect = lambda: events.append('restore')
        panel.root.destroy.side_effect = lambda: events.append('destroy')
        panel.close()
        self.assertFalse(panel.enabled.get())
        self.assertEqual(events, ['restore', 'destroy'])

    def test_close_failure_stops_heartbeat_and_keeps_retry_available(self):
        panel = self.panel()
        panel.enabled.set(True)
        panel.game.close.side_effect = RuntimeError('restore failed')
        with patch('app.messagebox.showerror'):
            panel.close()
        self.assertFalse(panel.enabled.get())
        panel.root.destroy.assert_not_called()
        panel.tick()
        panel.game.pulse_teleport_unlock.assert_not_called()
        panel.root.after.assert_called_once()

    def test_process_exit_clears_switch_and_allows_reconnect(self):
        panel = self.panel()
        panel.enabled.set(True)
        game = panel.game
        game.alive.return_value = False
        panel.tick()
        self.assertIsNone(panel.game)
        self.assertFalse(panel.enabled.get())
        game.close.assert_called_once()
        panel.connect_button.state.assert_called_with(['!disabled'])

    def test_connection_is_read_only_and_never_enables_switch(self):
        panel = self.panel()
        panel.game = None
        connected = Mock()
        panel.pending.put(connected)
        panel.tick()
        self.assertIs(panel.game, connected)
        self.assertFalse(panel.enabled.get())
        connected.start_teleport_unlock.assert_not_called()

    def test_lite_core_has_no_other_game_modifiers(self):
        for name in ('raw_write', 'patch', 'refill', 'set_dust', 'modifier', 'start_floor_lock', 'start_one_hit'):
            self.assertFalse(hasattr(Game, name), name)

    def test_game_close_keeps_handle_available_when_restore_needs_retry(self):
        game = Game.__new__(Game)
        game.handle = 42
        game.teleport_unlock = Mock()
        game.teleport_unlock.close.side_effect = RuntimeError('retry')
        with patch('core.close_handle') as close:
            with self.assertRaises(RuntimeError):
                game.close()
        self.assertEqual(game.handle, 42)
        close.assert_not_called()


if __name__ == '__main__':
    unittest.main()
