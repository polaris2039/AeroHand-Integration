#pragma once
#include <stdint.h>

// Single, rising-output 12-bit sensor. Thresholds are ADC counts, not newtons.
class ContactGate {
public:
    enum State { Calibrating, Clear, Contact, Fault };
    enum { ZeroSamples = 32, MaxSpan = 40, On = 120, Off = 60, GapMs = 30 };

    State state() const { return state_; }
    int baseline() const { return zero_; }
    int delta() const { return delta_; }
    bool inhibitClose() const { return latched_ || state_ != Clear; }

    // Call even if the acquisition task has no new frame. Faults require reset.
    void poll(uint32_t now) {
        if (started_ && uint32_t(now - last_) > GapMs) state_ = Fault;
    }

    void sample(uint32_t now, int raw) {
        poll(now);
        if (state_ == Fault) return;
        if (raw <= 0 || raw >= 4095) { state_ = Fault; return; }
        if (started_ && now == last_) return; // duplicate timestamp
        started_ = true;
        last_ = now;
        if (state_ == Calibrating) {
            if (raw < low_) low_ = raw;
            if (raw > high_) high_ = raw;
            sum_ += raw;
            if (high_ - low_ > MaxSpan) { state_ = Fault; return; }
            if (++count_ == ZeroSamples) {
                zero_ = (sum_ + ZeroSamples / 2) / ZeroSamples;
                if (zero_ + On >= 4095) { state_ = Fault; return; }
                previous_ = older_ = zero_;
                state_ = Clear;
            }
            return;
        }
        // A single spike cannot change the median of the last three samples.
        int lo = previous_ < older_ ? previous_ : older_;
        int hi = previous_ > older_ ? previous_ : older_;
        delta_ = (raw < lo ? lo : (raw > hi ? hi : raw)) - zero_;
        older_ = previous_;
        previous_ = raw;
        bool crossing = state_ == Clear ? delta_ >= On : delta_ <= Off;
        consecutive_ = crossing ? consecutive_ + 1 : 0;
        if (consecutive_ == 3) {
            consecutive_ = 0;
            state_ = state_ == Clear ? Contact : Clear;
            if (state_ == Contact) latched_ = true;
        }
    }

    // Start a new trial only after unloading the sensor.
    void reset() { *this = ContactGate(); }

private:
    State state_ = Calibrating;
    bool started_ = false, latched_ = false;
    uint32_t last_ = 0;
    int count_ = 0, low_ = 4095, high_ = 0, sum_ = 0;
    int zero_ = 0, previous_ = 0, older_ = 0, delta_ = 0, consecutive_ = 0;
};
