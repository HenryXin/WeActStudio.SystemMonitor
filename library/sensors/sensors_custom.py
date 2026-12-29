# turing-smart-screen-python - a Python system monitor and library for USB-C displays like Turing Smart Screen or XuanFang
# https://github.com/mathoudebine/turing-smart-screen-python/
# Copyright (C) 2021-2023  Matthieu Houdebine (mathoudebine)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

# This file allows to add custom data source as sensors and display them in System Monitor themes
# There is no limitation on how much custom data source classes can be added to this file
# See CustomDataExample theme for the theme implementation part

import math
import platform
from abc import ABC, abstractmethod
from typing import List


# Custom data classes must be implemented in this file, inherit the CustomDataSource and implement its 2 methods
class CustomDataSource(ABC):
    @abstractmethod
    def as_numeric(self) -> float:
        # Numeric value will be used for graph and radial progress bars
        # If there is no numeric value, keep this function empty
        pass

    @abstractmethod
    def as_string(self) -> str:
        # Text value will be used for text display and radial progress bar inner text
        # Numeric value can be formatted here to be displayed as expected
        # It is also possible to return a text unrelated to the numeric value
        # If this function is empty, the numeric value will be used as string without formatting
        pass

    @abstractmethod
    def last_values(self) -> List[float]:
        # List of last numeric values will be used for plot graph
        # If you do not want to draw a line graph or if your custom data has no numeric values, keep this function empty
        pass


# Example for a custom data class that has numeric and text values
class ExampleCustomNumericData(CustomDataSource):
    # This list is used to store the last 10 values to display a line graph
    last_val = [math.nan] * 10  # By default, it is filed with math.nan values to indicate there is no data stored

    def as_numeric(self) -> float:
        # Numeric value will be used for graph and radial progress bars
        # Here a Python function from another module can be called to get data
        # Example: self.value = my_module.get_rgb_led_brightness() / audio.system_volume() ...
        self.value = 75.845

        # Store the value to the history list that will be used for line graph
        self.last_val.append(self.value)
        # Also remove the oldest value from history list
        self.last_val.pop(0)

        return self.value

    def as_string(self) -> str:
        # Text value will be used for text display and radial progress bar inner text.
        # Numeric value can be formatted here to be displayed as expected
        # It is also possible to return a text unrelated to the numeric value
        # If this function is empty, the numeric value will be used as string without formatting
        # Example here: format numeric value: add unit as a suffix, and keep 1 digit decimal precision
        return f'{self.value:>5.1f}%'
        # Important note! If your numeric value can vary in size, be sure to display it with a default size.
        # E.g. if your value can range from 0 to 9999, you need to display it with at least 4 characters every time.
        # --> return f'{self.as_numeric():>4}%'
        # Otherwise, part of the previous value can stay displayed ("ghosting") after a refresh

    def last_values(self) -> List[float]:
        # List of last numeric values will be used for plot graph
        return self.last_val


# Example for a custom data class that only has text values
class ExampleCustomTextOnlyData(CustomDataSource):
    def as_numeric(self) -> float:
        # If there is no numeric value, keep this function empty
        pass

    def as_string(self) -> str:
        # If a custom data class only has text values, it won't be possible to display graph or radial bars
        return "Python: " + platform.python_version()

    def last_values(self) -> List[float]:
        # If a custom data class only has text values, it won't be possible to display line graph
        pass


# Cursor account usage sensors, used by the Cursor_Tokens_0.96Inch theme
class _CursorUsageSensor(CustomDataSource):
    def __init__(self):
        from library import cursor_usage
        self.cursor_usage = cursor_usage
        self.usage, self.error = cursor_usage.get_usage()

    def as_numeric(self) -> float:
        return None

    def as_string(self) -> str:
        if self.usage is None:
            return 'n/a'
        return self.text(self.usage)

    def text(self, usage) -> str:
        return 'n/a'

    def last_values(self) -> List[float]:
        return None


class _CursorTokenSensor(_CursorUsageSensor):
    key = 'total'

    def as_numeric(self) -> float:
        return float(self.usage[self.key]) if self.usage else None

    def text(self, usage) -> str:
        return self.cursor_usage.format_tokens(usage[self.key])


class CursorTotalTokens(_CursorTokenSensor):
    key = 'total'


class CursorInputTokens(_CursorTokenSensor):
    key = 'input'


class CursorOutputTokens(_CursorTokenSensor):
    key = 'output'


class CursorCacheTokens(_CursorTokenSensor):
    key = 'cache'


class CursorTodayTokens(_CursorTokenSensor):
    key = 'today'


class CursorPlanUsage(_CursorUsageSensor):
    def as_numeric(self) -> float:
        return self.usage['percent'] if self.usage else 0.0

    def text(self, usage) -> str:
        return f"{usage['percent']:.0f}%"


class CursorTopModel(_CursorUsageSensor):
    def text(self, usage) -> str:
        return ('top ' + usage['top_model'])[:14]


class CursorResetDate(_CursorUsageSensor):
    def text(self, usage) -> str:
        resets_at = usage['resets_at']
        if resets_at is None:
            return 'n/a'
        months = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')
        return f'{months[resets_at.month - 1]} {resets_at.day}'


class CursorUsagePages(_CursorUsageSensor):
    """Cycles through pages of usage details below the theme header."""
    page = 0

    def as_numeric(self) -> float:
        from library import cursor_usage_view
        from library.display import display
        image = cursor_usage_view.render(self.usage, self.error, CursorUsagePages.page)
        display.lcd.DisplayPILImage(image, 0, cursor_usage_view.TOP)
        CursorUsagePages.page = (CursorUsagePages.page + 1) % len(cursor_usage_view.PAGES)
        return None

    def as_string(self) -> str:
        return None


class CursorUsageStatus(_CursorUsageSensor):
    def as_string(self) -> str:
        if self.error:
            return self.error
        if self.usage is None:
            return 'n/a'
        return 'upd ' + self.usage['updated_at'].strftime('%H:%M')
