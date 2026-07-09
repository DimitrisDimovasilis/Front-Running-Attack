// SPDX-License-Identifier: MIT
pragma solidity ^0.7.6;

/**
 * @title SimpleAuction
 * @author Educational Example — Διπλωματική Εργασία (Επίθεση #2: Front-running)
 * @notice ⚠️  ΠΡΟΣΟΧΗ: Αυτό το contract χρησιμοποιείται για την πειραματική
 *         επίδειξη επίθεσης Front-running / Transaction Ordering. Η «ευπάθεια»
 *         ΔΕΝ είναι σφάλμα κώδικα αλλά ΕΓΓΕΝΕΣ χαρακτηριστικό των ανοιχτών
 *         δημοπρασιών: οι προσφορές είναι δημόσια ορατές και το αποτέλεσμα
 *         εξαρτάται από τη ΣΕΙΡΑ με την οποία επιβεβαιώνονται οι συναλλαγές.
 *
 * @dev Σενάριο (βάσει οδηγιών καθηγητή, email 2026-07-03):
 *        1. Ο πωλητής (owner) ανοίγει τη δημοπρασία για ορισμένο χρόνο.
 *        2. Ένας νόμιμος χρήστης (θύμα) υποβάλλει προσφορά bid() με ETH.
 *        3. Ένας επιτιθέμενος (attacker), παρατηρώντας την προσφορά του θύματος
 *           στο δίκτυο, υποβάλλει ελαφρώς υψηλότερη ανταγωνιστική προσφορά.
 *        4. Αν η προσφορά του attacker επιβεβαιωθεί με τρόπο που τον καθιστά
 *           τελικό «highestBidder», έχει επηρεάσει το αποτέλεσμα της δημοπρασίας
 *           εκμεταλλευόμενος τη σειρά/ορατότητα των συναλλαγών (front-running).
 *
 *      Μηχανισμός δημοπρασίας: English / open ascending-price auction.
 *        - Κερδίζει η ΥΨΗΛΟΤΕΡΗ προσφορά.
 *        - Κάθε προσφορά πρέπει να ξεπερνά αυστηρά την τρέχουσα highestBid.
 *        - Ο εκτοπισμένος προηγούμενος πλειοδότης μπορεί να αποσύρει (pull)
 *          το ποσό του μέσω withdraw() — μοτίβο withdrawal για αποφυγή
 *          παράπλευρης ευπάθειας reentrancy στην επιστροφή χρημάτων.
 *
 *      Πηγή προτύπου: Solidity documentation — "Simple Open Auction"
 *        (https://docs.soliditylang.org/en/v0.7.6/solidity-by-example.html).
 */
contract SimpleAuction {

    // ─────────────────────────────────────────────
    // Κατάσταση Δημοπρασίας
    // ─────────────────────────────────────────────

    address public owner;            // Πωλητής / δημιουργός της δημοπρασίας
    uint256 public auctionEndTime;   // Χρονική στιγμή λήξης (unix timestamp)

    address public highestBidder;    // Τρέχων επικρατέστερος πλειοδότης
    uint256 public highestBid;       // Τρέχουσα υψηλότερη προσφορά (wei)

    bool public ended;               // Έγινε οριστικοποίηση (auctionEnd);

    // Ποσά προς επιστροφή σε εκτοπισμένους πλειοδότες (μοτίβο pull-payment)
    mapping(address => uint256) public pendingReturns;

    // ─────────────────────────────────────────────
    // Γεγονότα (events) — αποτυπώνουν τη ροή για το dataset
    // ─────────────────────────────────────────────

    /// @notice Εκπέμπεται όταν μια νέα προσφορά γίνεται η υψηλότερη.
    event HighestBidIncreased(address indexed bidder, uint256 amount);

    /// @notice Εκπέμπεται όταν ένας προηγούμενος πλειοδότης εκτοπίζεται.
    event BidOutbid(address indexed previousBidder, uint256 amount);

    /// @notice Εκπέμπεται όταν εκτοπισμένος πλειοδότης αποσύρει τα χρήματά του.
    event WithdrawalMade(address indexed bidder, uint256 amount);

    /// @notice Εκπέμπεται κατά την οριστικοποίηση της δημοπρασίας.
    event AuctionEnded(address indexed winner, uint256 amount);

    // ─────────────────────────────────────────────
    // Κατασκευαστής
    // ─────────────────────────────────────────────

    /**
     * @param _biddingSeconds Διάρκεια δημοπρασίας σε δευτερόλεπτα από το deploy.
     */
    constructor(uint256 _biddingSeconds) {
        owner = msg.sender;
        auctionEndTime = block.timestamp + _biddingSeconds;
    }

    // ─────────────────────────────────────────────
    // Υποβολή Προσφοράς
    // ─────────────────────────────────────────────

    /**
     * @notice Υποβολή προσφοράς. Το ETH που στέλνεται (msg.value) είναι η προσφορά.
     * @dev Η προσφορά πρέπει να ξεπερνά αυστηρά την τρέχουσα highestBid.
     *      Ο προηγούμενος highestBidder ΔΕΝ πληρώνεται απευθείας εδώ· το ποσό
     *      του καταχωρείται στο pendingReturns για μεταγενέστερη ασφαλή απόσυρση.
     *
     *      ⚠️  Επιφάνεια front-running: επειδή η bid() και το msg.value είναι
     *      δημόσια ορατά στο δίκτυο πριν επιβεβαιωθούν, ένας attacker μπορεί να
     *      παρατηρήσει την προσφορά του θύματος και να υποβάλει ανταγωνιστική
     *      προσφορά που τον καθιστά τελικό νικητή, ανάλογα με τη σειρά ένταξης.
     */
    function bid() external payable {
        require(block.timestamp <= auctionEndTime, "Auction: has already ended");
        require(msg.value > highestBid,            "Auction: bid not high enough");

        // Αν υπήρχε προηγούμενος πλειοδότης, το ποσό του γίνεται αποσύρσιμο.
        if (highestBid != 0) {
            pendingReturns[highestBidder] += highestBid;
            emit BidOutbid(highestBidder, highestBid);
        }

        highestBidder = msg.sender;
        highestBid    = msg.value;
        emit HighestBidIncreased(msg.sender, msg.value);
    }

    // ─────────────────────────────────────────────
    // Απόσυρση Εκτοπισμένης Προσφοράς (pull-payment)
    // ─────────────────────────────────────────────

    /**
     * @notice Ένας εκτοπισμένος πλειοδότης αποσύρει το ποσό της προσφοράς του.
     * @return success Αν η μεταφορά ολοκληρώθηκε.
     */
    function withdraw() external returns (bool success) {
        uint256 amount = pendingReturns[msg.sender];
        require(amount > 0, "Auction: nothing to withdraw");

        // Effects πριν Interaction (μοτίβο checks-effects-interactions).
        pendingReturns[msg.sender] = 0;

        (bool ok, ) = msg.sender.call{value: amount}("");
        if (!ok) {
            // Επαναφορά της οφειλής αν αποτύχει η μεταφορά.
            pendingReturns[msg.sender] = amount;
            return false;
        }

        emit WithdrawalMade(msg.sender, amount);
        return true;
    }

    // ─────────────────────────────────────────────
    // Οριστικοποίηση Δημοπρασίας
    // ─────────────────────────────────────────────

    /**
     * @notice Κλείνει τη δημοπρασία και μεταφέρει την υψηλότερη προσφορά στον owner.
     * @dev Μπορεί να κληθεί μόνο μετά τη λήξη και μόνο μία φορά.
     */
    function auctionEnd() external {
        require(block.timestamp >= auctionEndTime, "Auction: not yet ended");
        require(!ended,                            "Auction: end already called");

        ended = true;
        emit AuctionEnded(highestBidder, highestBid);

        if (highestBid > 0) {
            (bool ok, ) = payable(owner).call{value: highestBid}("");
            require(ok, "Auction: transfer to owner failed");
        }
    }

    // ─────────────────────────────────────────────
    // Βοηθητικές view συναρτήσεις (για scripts/dataset)
    // ─────────────────────────────────────────────

    /// @notice Επιστρέφει το υπόλοιπο ETH που κρατά το contract.
    function getContractBalance() external view returns (uint256) {
        return address(this).balance;
    }

    /// @notice Επιστρέφει true αν η δημοπρασία έχει λήξει χρονικά.
    function isExpired() external view returns (bool) {
        return block.timestamp > auctionEndTime;
    }
}
