import Foundation

/// Duration/Clock-based Task.sleep requires iOS 16. Keep delays cancellable on iOS 15.
struct CompatDelay: Sendable, Equatable, Comparable {
    let nanoseconds: UInt64
    static let zero = CompatDelay(nanoseconds: 0)

    static func seconds(_ value: Double) -> Self { converted(value, scale: 1_000_000_000) }
    static func seconds<T: BinaryInteger>(_ value: T) -> Self { seconds(Double(value)) }
    static func milliseconds(_ value: Double) -> Self { converted(value, scale: 1_000_000) }
    static func milliseconds<T: BinaryInteger>(_ value: T) -> Self { milliseconds(Double(value)) }

    private static func converted(_ value: Double, scale: Double) -> Self {
        let result = value * scale
        guard !result.isNaN, result > 0 else { return .zero }
        if !result.isFinite || result >= Double(UInt64.max) { return Self(nanoseconds: .max) }
        return Self(nanoseconds: UInt64(result))
    }

    static func < (lhs: Self, rhs: Self) -> Bool { lhs.nanoseconds < rhs.nanoseconds }
}

extension Task where Success == Never, Failure == Never {
    static func compatSleep(for duration: CompatDelay) async throws {
        try await Task.sleep(nanoseconds: duration.nanoseconds)
    }
}
