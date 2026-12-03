import XCTest
@testable import STV

final class Compat15Tests: XCTestCase {
    func testDelayConversion() {
        XCTAssertEqual(CompatDelay.seconds(1).nanoseconds, 1_000_000_000)
        XCTAssertEqual(CompatDelay.seconds(2.4).nanoseconds, 2_400_000_000)
        XCTAssertEqual(CompatDelay.milliseconds(150).nanoseconds, 150_000_000)
        XCTAssertEqual(CompatDelay.seconds(-1), .zero)
        XCTAssertEqual(CompatDelay.seconds(.nan), .zero)
        XCTAssertEqual(CompatDelay.seconds(.infinity).nanoseconds, .max)
        XCTAssertLessThan(CompatDelay.milliseconds(1), .seconds(1))
    }

    func testSleepRemainsCancellable() async {
        let task = Task { try await Task.compatSleep(for: .seconds(60)) }
        task.cancel()
        do {
            try await task.value
            XCTFail("Cancelled waits must not complete normally")
        } catch {
            XCTAssertTrue(error is CancellationError)
        }
    }

    func testSheetDetentsRemainHashable() {
        let detents: Set<CompatSheetDetent> = [.medium, .large, .height(270), .height(270)]
        XCTAssertEqual(detents.count, 3)
    }
}
