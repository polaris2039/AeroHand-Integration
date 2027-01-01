#include "touch/contact_gate.h"
#include <cassert>
#include <cstdio>

struct Trial {
    ContactGate g;
    uint32_t t = 0;
    void feed(int sample, int n = 1) {
        while (n--) g.sample(t += 5, sample);
    }
    void zero() {
        feed(1000, 31);
        assert(g.inhibitClose());
        feed(1000);
        assert(g.baseline() == 1000 && !g.inhibitClose());
    }
};

int main() {
    Trial a;
    a.zero();
    a.feed(1300);
    a.feed(1000, 4);
    assert(!a.g.inhibitClose());
    a.feed(1119, 6);
    assert(!a.g.inhibitClose());
    a.feed(1120, 3);
    for (int i = 0; i < 5; ++i) a.g.sample(a.t, 1120);
    assert(!a.g.inhibitClose());
    a.feed(1120);
    assert(a.g.state() == ContactGate::Contact && a.g.inhibitClose());
    std::printf("contact at %u ms, delta %d\n", unsigned(a.t), a.g.delta());
    a.feed(1061, 6);
    assert(a.g.state() == ContactGate::Contact);
    a.feed(1060, 4);
    assert(a.g.state() == ContactGate::Clear && a.g.inhibitClose());
    a.g.reset();
    a.zero();

    Trial b;
    b.t = UINT32_MAX - 170;
    b.zero();
    b.feed(1000, 5);
    b.g.poll(b.t + 30);
    assert(!b.g.inhibitClose());
    b.g.poll(b.t + 31);
    b.feed(1000, 40);
    assert(b.g.state() == ContactGate::Fault && b.g.inhibitClose());

    Trial c;
    c.feed(1000);
    c.feed(1041);
    assert(c.g.state() == ContactGate::Fault);
    c.g.reset();
    c.feed(3990, 32);
    assert(c.g.state() == ContactGate::Fault);
    int bad[] = {-1, 0, 4095, 8000};
    for (int raw : bad) {
        c.g.reset();
        c.zero();
        c.feed(raw);
        assert(c.g.state() == ContactGate::Fault && c.g.inhibitClose());
    }
    std::puts("contact, release latch, reset, timing and input checks passed");
}
