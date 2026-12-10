"""Compile and execute the real generated PID sizing helpers in isolation."""
import importlib.util
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

PATCH = Path(__file__).parent / "patches/restore-pjx110-pids.py"
SPEC = importlib.util.spec_from_file_location("pid_patch", PATCH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class PidAllocationTests(unittest.TestCase):
    def test_generated_allocation_has_no_uninitialized_pointer(self):
        source = PATCH.read_text()
        self.assertIn("cgrp = kzalloc(pjx110_cgrp_alloc_size(level), GFP_KERNEL);", source)
        self.assertNotIn("pjx110_cgrp_alloc_size(cgrp, level)", source)
        self.assertIn("return (void *)cgrp + pjx110_cgrp_base_size(cgrp->level);", MODULE.HELPERS)
        helpers = []
        for name in ("pjx110_cgrp_base_size", "pjx110_cgrp_alloc_size"):
            match = re.search(r"static inline size_t "+name+r"\([^)]*\)\n\{.*?\n\}", MODULE.HELPERS, re.S)
            self.assertIsNotNone(match)
            helpers.append(match.group(0))
        # Minimal host C fixture: actual emitted helpers, equivalent
        # overflow-safe sizing primitives, not a substitute for kernel build.
        c = r"""
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <assert.h>
struct cgroup { uint64_t base[210]; struct cgroup *ancestors[]; };
struct pjx110_cgrp_pids { void *css; void *head[2]; };
static size_t size_add(size_t a, size_t b) {
    return b > SIZE_MAX-a ? SIZE_MAX : a+b;
}
static size_t size_mul(size_t a, size_t b) {
    return b && a > SIZE_MAX/b ? SIZE_MAX : a*b;
}
#define struct_size(p, member, count) size_add(sizeof(*(p)), size_mul((count), sizeof(*(p)->member)))
""" + "\n".join(helpers) + r"""
int main(void) {
    for (int level=0; level<128; ++level) {
        size_t base = sizeof(struct cgroup) + ((size_t)level+1)*sizeof(struct cgroup *);
        assert(pjx110_cgrp_base_size(level) == base);
        assert(pjx110_cgrp_alloc_size(level) == base + sizeof(struct pjx110_cgrp_pids));
        struct cgroup *cgrp;
        cgrp = calloc(1, pjx110_cgrp_alloc_size(level));
        assert(cgrp);
        struct pjx110_cgrp_pids *tail = (void *)cgrp + pjx110_cgrp_base_size(level);
        tail->css = cgrp;
        assert(tail->css == cgrp);
        assert(cgrp->ancestors[level] == NULL);
        free(cgrp);
    }
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"size.c"
            exe = Path(tmp)/"size"
            p.write_text(c)
            subprocess.run(["cc", "-std=gnu11", "-O2", "-Wall", "-Wextra",
                            "-Werror", "-Wuninitialized", str(p), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

if __name__ == "__main__":
    unittest.main()
