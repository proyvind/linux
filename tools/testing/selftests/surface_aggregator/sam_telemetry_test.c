// SPDX-License-Identifier: GPL-2.0
#include <assert.h>
#include <stdio.h>
#include <string.h>

enum ssam_controller_state {
	SSAM_CONTROLLER_UNINITIALIZED,
	SSAM_CONTROLLER_INITIALIZED,
	SSAM_CONTROLLER_STARTED,
	SSAM_CONTROLLER_STOPPED,
	SSAM_CONTROLLER_SUSPENDED,
};

static const char *ssam_controller_state_name(enum ssam_controller_state state)
{
	switch (state) {
	case SSAM_CONTROLLER_UNINITIALIZED:
		return "uninitialized";
	case SSAM_CONTROLLER_INITIALIZED:
		return "initialized";
	case SSAM_CONTROLLER_STARTED:
		return "started";
	case SSAM_CONTROLLER_STOPPED:
		return "stopped";
	case SSAM_CONTROLLER_SUSPENDED:
		return "suspended";
	default:
		return "unknown";
	}
}

int main(void)
{
	assert(strcmp(ssam_controller_state_name(SSAM_CONTROLLER_UNINITIALIZED), "uninitialized") == 0);
	assert(strcmp(ssam_controller_state_name(SSAM_CONTROLLER_INITIALIZED), "initialized") == 0);
	assert(strcmp(ssam_controller_state_name(SSAM_CONTROLLER_STARTED), "started") == 0);
	assert(strcmp(ssam_controller_state_name(SSAM_CONTROLLER_STOPPED), "stopped") == 0);
	assert(strcmp(ssam_controller_state_name(SSAM_CONTROLLER_SUSPENDED), "suspended") == 0);
	assert(strcmp(ssam_controller_state_name((enum ssam_controller_state)99), "unknown") == 0);
	printf("sam_telemetry_test: all 6 state mapping assertions passed\n");
	return 0;
}
