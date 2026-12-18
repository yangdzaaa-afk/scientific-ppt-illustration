// SPDX-License-Identifier: MIT
#include <Origin.h>
#include <mswin.h>

// Called inside the automation server, never inferred from window titles.
int spi_private_pid()
{
    return GetCurrentProcessId();
}
