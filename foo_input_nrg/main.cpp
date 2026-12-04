#include "stdafx.h"

DECLARE_COMPONENT_VERSION(
	"Nero NRG Input & Archive",
	"1.0.0",
	"Reads and plays Audio CD (.nrg) tracks and Data CD/DVD (.nrg ISO9660/Joliet) images in foobar2000."
);

VALIDATE_COMPONENT_FILENAME("foo_input_nrg.dll");

FOOBAR2000_IMPLEMENT_CFG_VAR_DOWNGRADE;
